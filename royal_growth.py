"""Automatic, bounded, free-only adaptation. Never executes model-produced instructions."""
import json
import re
import time
import threading
import royal_dialogue as rd
import freefirst
import model_catalog

VERSION="14.0"
MODES=("royal","playful","intellectual","work","attentive","creative")
RULES={
 "natural":"Говори естественными фразами, без канцелярских и служебных оборотов.",
 "presence":"В лёгкой беседе и безобидной художественной сцене отвечай непосредственно от лица персонажа; не переходи к техническому самоописанию без прямого вопроса. Реальные возможности описывай честно.",
 "warm":"Добавляй умеренную естественную теплоту, если это уместно.",
 "variety":"Меняй вступления и образные обороты, не повторяй старые шутки.",
 "questions":"Не заканчивай реплику вопросом без смысловой необходимости.",
 "titles":"Не повторяй титул и число хвостов без причины.",
 "no_redirect":"Не превращай дружескую беседу в предложение поработать.",
 "verify":"Перед ответом сопоставь выводы с исходными данными и ограничениями; явно разделяй проверенное и предположения.",
 "structure":"Для сложной задачи выдели зависимости и критерии результата, затем проверь, что ответ им соответствует.",
 "recall":"Учитывай найденные прежние решения и исправления; не спрашивай повторно уже известное и не выдавай старое предположение за факт.",
 "alternatives":"Если есть содержательный выбор, сопоставь варианты по существенным критериям, не выдумывая данные.",
 "hypotheses":"Для неоднозначной задачи рассмотри правдоподобные гипотезы и что могло бы их опровергнуть.",
 "uncertainty":"Различай неизвестное, предположение и подтверждённое; обозначай степень неопределённости без вымышленных процентов.",
 "consequences":"Учитывай существенные последствия и зависимости решения.",
}
CUES={"как робот":"natural","слишком официально":"natural","слишком сухо":"warm",
 "не повторяйся":"variety","слишком много титулов":"titles","слишком много вопросов":"questions",
 "не предлагай каждый раз поработать":"no_redirect",
 "проверь логику":"verify","ошибка в рассуждении":"verify","ты противоречишь себе":"verify",
 "пропустила условия":"structure","нет плана":"structure",
 "ты забыла решение":"recall","ты забыла что мы обсуждали":"recall","опять спрашиваешь одно и то же":"recall",
 "сравни варианты":"alternatives","не учла альтернативы":"alternatives", "проверь гипотезы":"hypotheses","не учла последствия":"consequences","не выдумывай факты":"uncertainty"}
SOCIAL=("royal","playful","attentive")
REASONING=("work","intellectual","creative")
COGNITIVE=("verify","structure","recall","alternatives","hypotheses","uncertainty","consequences")
MIN_NEW=5
INTERVAL=6*3600
MAX_DAILY=2
TTL=30*86400
LOCK=threading.Lock()

def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS growth_state(id INTEGER PRIMARY KEY CHECK(id=1),enabled INTEGER NOT NULL DEFAULT 1,
      through_id INTEGER NOT NULL DEFAULT 0,last_attempt INTEGER NOT NULL DEFAULT 0,status TEXT NOT NULL DEFAULT 'waiting');
    INSERT OR IGNORE INTO growth_state(id) VALUES(1);
    CREATE TABLE IF NOT EXISTS growth_runs(id INTEGER PRIMARY KEY,started INTEGER NOT NULL,through_id INTEGER NOT NULL,
      status TEXT NOT NULL,model TEXT NOT NULL DEFAULT '',mode TEXT NOT NULL DEFAULT '',code TEXT NOT NULL DEFAULT '');
    CREATE TABLE IF NOT EXISTS growth_rules(mode TEXT NOT NULL,code TEXT NOT NULL,run_id INTEGER NOT NULL,
      activated INTEGER NOT NULL,active INTEGER NOT NULL DEFAULT 1,PRIMARY KEY(mode,code));
    CREATE TABLE IF NOT EXISTS growth_usage(answer_id INTEGER NOT NULL,mode TEXT NOT NULL,code TEXT NOT NULL,run_id INTEGER NOT NULL,
      PRIMARY KEY(answer_id,mode,code));
    """)
    c.execute("INSERT OR IGNORE INTO queen_versions(version) VALUES(?)",(VERSION,))

def recover(c):
    c.execute("UPDATE growth_runs SET status='interrupted' WHERE status='running'")
    c.execute("UPDATE growth_state SET status='interrupted' WHERE status='running'")

def set_enabled(c,value):
    if type(value) is not bool:raise ValueError("Недопустимый режим развития")
    c.execute("UPDATE growth_state SET enabled=?,status=? WHERE id=1",(int(value),"waiting" if value else "paused"))

def enabled(c):
    return bool(c.execute("SELECT enabled FROM growth_state WHERE id=1").fetchone()[0])

def permitted(code,mode,config):
    if config["adaptation"]!="auto":return False
    if code in COGNITIVE:return mode in REASONING
    if mode not in SOCIAL:return False
    if code=="warm" and (mode=="attentive" or config["warmth"]!="balanced"):return False
    return code in RULES

def active(c,mode,config,now=None):
    if not enabled(c):return []
    now=int(time.time()) if now is None else now
    return [(r["code"],r["run_id"]) for r in c.execute("""SELECT code,run_id FROM growth_rules
        WHERE mode=? AND active=1 AND activated>? ORDER BY activated DESC,code LIMIT 3""",(mode,now-TTL))
        if permitted(r["code"],mode,config)]

def track(c,answer_id,policy):
    for code,run_id in policy.get("growth_rules",[]):
        c.execute("INSERT OR IGNORE INTO growth_usage VALUES(?,?,?,?)",(answer_id,policy["mode"],code,run_id))
    c.execute("DELETE FROM growth_usage WHERE answer_id NOT IN (SELECT answer_id FROM royal_voice_turns)")

def review(c):
    # Only explicit feedback tied to an answer in which the current rule was used.
    for r in c.execute("SELECT mode,code,run_id FROM growth_rules WHERE active=1").fetchall():
        bad=c.execute("""SELECT COUNT(DISTINCT u.answer_id) FROM growth_usage u JOIN royal_feedback f ON f.target_id=u.answer_id
           WHERE u.mode=? AND u.code=? AND u.run_id=? AND f.kind='negative'""",(r["mode"],r["code"],r["run_id"])).fetchone()[0]
        if bad>=2:
            c.execute("UPDATE growth_rules SET active=0 WHERE mode=? AND code=? AND run_id=?",(r["mode"],r["code"],r["run_id"]))

def evidence(c):
    # Only fixed categories and counts leave the device, never raw messages, IDs or memory.
    counts={}
    for r in c.execute("""SELECT v.mode,u.content FROM royal_feedback f JOIN royal_voice_turns v ON v.answer_id=f.target_id
       JOIN messages u ON u.id=f.source_id WHERE f.kind='style' ORDER BY f.source_id DESC LIMIT 40"""):
        code=CUES.get(rd.clean(r["content"]))
        if code and r["mode"] in MODES:counts[(r["mode"],code)]=counts.get((r["mode"],code),0)+1
    for r in c.execute("SELECT mode,SUM(drift) n FROM (SELECT mode,drift FROM royal_voice_quality ORDER BY answer_id DESC LIMIT 40) GROUP BY mode"):
        if r["mode"] in SOCIAL and r["n"]>=2:counts[(r["mode"],"presence")]=r["n"]
    recent={}
    for r in c.execute("""SELECT v.mode,m.content FROM royal_voice_turns v JOIN messages m ON m.id=v.answer_id
      LEFT JOIN chat_jobs j ON j.answer_id=m.id WHERE (j.status IS NULL OR j.status='done')
      ORDER BY v.answer_id DESC LIMIT 40"""):
        mode=r["mode"]
        if mode not in SOCIAL:continue
        text=rd.clean(r["content"][:600])
        stats=recent.setdefault(mode,{"total":0,"questions":0,"titles":0,"openings":{}})
        stats["total"]+=1
        stats["questions"]+=int(r["content"].rstrip().endswith("?"))
        stats["titles"]+=int("двадцать хвостов" in text or "королевская гордость" in text)
        words=re.findall(r"[^\W_]+",re.sub(r"^хозяин[,: ]+","",text))[:5]
        if len(words)>=3:
            key=" ".join(words);stats["openings"][key]=stats["openings"].get(key,0)+1
    for mode,s in recent.items():
        for code,n in (("questions",s["questions"]),("titles",s["titles"]),("variety",sum(v-1 for v in s["openings"].values() if v>1))):
            if s["total"]>=5 and n>=3 and n*2>=s["total"]:
                counts[(mode,code)]=max(counts.get((mode,code),0),n)
    config=rd.settings(c)
    rows=[]
    for (mode,code),n in sorted(counts.items()):
        if n<2 or not permitted(code,mode,config):continue
        # A rule is proposed once per evidence window; no resurrection of rolled-back rules.
        if c.execute("SELECT 1 FROM growth_rules WHERE mode=? AND code=?",(mode,code)).fetchone():continue
        rows.append({"mode":mode,"code":code,"count":n})
    return rows

def claim(c,now):
    state=c.execute("SELECT * FROM growth_state WHERE id=1").fetchone()
    if not state["enabled"] or now-state["last_attempt"]<INTERVAL:return None
    if c.execute("SELECT COUNT(*) FROM growth_runs WHERE started>?",(now-86400,)).fetchone()[0]>=MAX_DAILY:return None
    rows=c.execute("""SELECT COUNT(*) n,MAX(answer_id) last FROM royal_experience WHERE status='done' AND answer_id>?""",(state["through_id"],)).fetchone()
    if rows["n"]<MIN_NEW:return None
    candidates=evidence(c)
    if not candidates:
        c.execute("UPDATE growth_state SET status='collecting' WHERE id=1")
        return None
    run=c.execute("INSERT INTO growth_runs(started,through_id,status) VALUES(?,?,'running')",(now,rows["last"])).lastrowid
    c.execute("UPDATE growth_state SET last_attempt=?,status='running' WHERE id=1",(now,))
    return run,candidates

def choose(raw,candidates):
    if not isinstance(raw,str) or len(raw)>600:raise ValueError("Invalid proposal")
    obj=json.loads(raw)
    if not isinstance(obj,dict) or set(obj)!={"mode","code"}:raise ValueError("Invalid proposal")
    if obj=={"mode":"","code":""}:return None
    if not any(obj["mode"]==r["mode"] and obj["code"]==r["code"] for r in candidates):
        raise ValueError("Proposal outside validated candidates")
    return obj["mode"],obj["code"]

def run_once(core,now=None):
    if not LOCK.acquire(blocking=False):return False
    run=None;model="";status="error";choice=None
    try:
        if core.CHAT_LOCK.locked() or core.UPDATE_LOCK.locked():return False
        cfg=core.config()
        if not cfg.get("api_key"):return False
        now=int(time.time()) if now is None else now
        with core.db() as c:
            review(c)
            claimed=claim(c,now)
        if not claimed:return False
        run,candidates=claimed
        # Fresh official public tariff check every learning run. Fail closed.
        prices=freefirst.prices(core,force=True)
        if not prices.get("ok") or not prices.get("ids"):
            status="no_free";return False
        cards=freefirst.get(core.config(),"available_models",{})
        if not 0<=time.time()-cards.get("checked",0)<900:
            response=core.cloud("/models",key=cfg["api_key"])
            cards={"checked":time.time(),"cards":model_catalog.catalog(response["data"])}
        ranked=freefirst.rank(cards.get("cards",[]),set(prices["ids"]),freefirst.get(core.config(),"free_cooldowns",{}))
        if not ranked:
            status="no_free";return False
        model=ranked[0]["id"]
        # Never route through the selected chat model or fall back to a paid one.
        with core.db() as c:
            if not enabled(c):status="paused";return False
        if core.config().get("api_key")!=cfg["api_key"] or core.UPDATE_LOCK.locked() or core.CHAT_LOCK.locked():
            status="deferred";return False
        payload={"model":model,"messages":[{"role":"system","content":
            "Выбери одно полезное улучшение общения из допустимых кандидатов. Учитывай только повторяемые наблюдения. "
            "Верни строго JSON с полями mode и code из одной строки списка; если нет полезного варианта, оба поля пустые. "
            "Не генерируй инструкции, текст личности или код."},
            {"role":"user","content":json.dumps({"candidates":candidates,"rules":{k:RULES[k] for k in RULES}},ensure_ascii=False)}],
            "max_completion_tokens":256}
        result=core.cloud("/chat/completions",payload,key=cfg["api_key"])
        choice=choose(result["choices"][0]["message"]["content"],candidates)
        status="no_change" if choice is None else "applied"
        return True
    except Exception:
        core.logging.warning("Automatic free growth failed; no retry or paid fallback")
        return False
    finally:
        try:
            if run is not None:
                with core.db() as c:
                    if status=="applied":
                        mode,code=choice
                        if not enabled(c) or not permitted(code,mode,rd.settings(c)) or not any(r["mode"]==mode and r["code"]==code for r in evidence(c)):
                            status="rejected"
                        else:
                            c.execute("INSERT OR IGNORE INTO growth_rules(mode,code,run_id,activated) VALUES(?,?,?,?)",(mode,code,run,now))
                    c.execute("UPDATE growth_runs SET status=?,model=?,mode=?,code=? WHERE id=?",(status,model,*(choice or ("","")),run))
                    c.execute("UPDATE growth_state SET status=CASE WHEN enabled=0 THEN 'paused' ELSE ? END WHERE id=1",(status,))
                    if status in ("applied","no_change","rejected"):
                        c.execute("UPDATE growth_state SET through_id=max(through_id,(SELECT through_id FROM growth_runs WHERE id=?)) WHERE id=1",(run,))
                    c.execute("DELETE FROM growth_runs WHERE id IN (SELECT id FROM growth_runs ORDER BY id DESC LIMIT -1 OFFSET 200)")
        finally:LOCK.release()

def snapshot(c):
    s=dict(c.execute("SELECT enabled,status,last_attempt FROM growth_state WHERE id=1").fetchone())
    s["rules"]=[dict(r) for r in c.execute("SELECT mode,code,active,activated FROM growth_rules ORDER BY activated DESC")]
    s["active"]=sum(bool(r["active"]) and r["activated"]>time.time()-TTL for r in s["rules"])
    s["runs"]=[dict(r) for r in c.execute("SELECT started,status,model,mode,code FROM growth_runs ORDER BY id DESC LIMIT 12")]
    s["total"]=c.execute("SELECT COUNT(*) FROM growth_runs").fetchone()[0]
    s["domains"]={name:sum(bool(r["active"]) and r["activated"]>time.time()-TTL and ((r["code"] in COGNITIVE)==cognitive) for r in s["rules"]) for name,cognitive in (("dialogue",False),("reasoning",True))}
    return s
