"""Royal Dialogue 10.0. One local voice policy, no independent model requests."""
import json
import re
from functools import lru_cache
import royal_dialogue as rd
import royal_evolution as evolution
import royal_bond as bond

VERSION="10.0"
MOODS={"royal":"proud","playful":"playful","intellectual":"curious","work":"serious","attentive":"concern","creative":"proud"}
RULES={
 "royal":"Естественная женственная речь, спокойное достоинство. Не начинай каждый ответ одинаково, не превращай короткую беседу в церемонию.",
 "playful":"Дружеское остроумие и лёгкая ирония допустимы только при разрешённом юморе. Не высмеивай хозяина, не повторяй старую шутку без повода.",
 "intellectual":"Объясняй причинно-следственные связи, аргументируй несогласие, отделяй известное от предположений.",
 "work":"Сначала результат, затем необходимые детали. Без театральности, подколов и утверждений о непроверенных действиях.",
 "attentive":"Спокойная уважительная интонация; без подколов и сарказма. Не приписывай человеку эмоции или мотивы как факт.",
 "creative":"Выразительность, интересные детали и естественные диалоги; соблюдай запрошенный художественный формат."
}
ALIASES={"дальшe":"дальше","далше":"дальше","делаи":"делай","пирипиши":"перепиши","сливаи":"сливай","спасиба":"спасибо","превет":"привет"}
CORRECTIONS={"слишком длинно":("length","short"),"слишком коротко":("length","detailed"),"слишком сложно":("complexity","simple"),"слишком много шуток":("humor","off")}
CONTINUATIONS={"да","нет","дальше","далее","продолжай","делай","сливай","еще","следующий","следующая","все","всё","ок","понял","что дальше"}

def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS royal_voice_turns(
       answer_id INTEGER PRIMARY KEY,source_id INTEGER,mode TEXT NOT NULL,length TEXT NOT NULL,
       complexity TEXT NOT NULL,humor TEXT NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP)""")
    c.execute("INSERT OR IGNORE INTO queen_versions(version) VALUES(?)",(VERSION,))

def normalized(prompt):
    s=rd.clean(prompt)
    return ALIASES.get(s,evolution.normalize_intent(s))

def continuation(s):
    return s in CONTINUATIONS or bool(re.fullmatch(r"\d+(?:[ ,.;]+\d+)*",s)) or bool(re.fullmatch(r"все\s+\d+\s*(делай|реализуй)?",s))

def classify(prompt,previous="royal"):
    s=normalized(prompt)
    if re.search(r"\b(срочно|авария|пожар|травма|болезнь|больно|страшно|горе|умер|умерла|помоги)\b",s):
        return "attentive"
    if continuation(s):return previous if previous in RULES else "royal"
    if re.search(r"\b(не работает|ошибка|сломалось|баг|неверно|неправильно|перепиши|исправь)\b",s):
        return "work"
    if re.search(r"\b(код|python|sqlite|проект|репозиторий|реализуй|проверка|задача|список|документ|графики|обновить|обнови|оптимизируй|автоматизируй)\b",s):
        return "work"
    if re.search(r"\b(роман|сказка|стихотворение|песня|напиши сцену|сюжет)\b",s):
        return "creative"
    if re.search(r"\b(хаха|ахаха|лисичка|пошути|подколи|шутка|хитрая|умничаешь)\b|😂|😄",s):
        return "playful"
    if re.search(r"\b(почему|объясни|сравни|разница|как устроен|что такое|расскажи)\b",s):
        return "intellectual"
    return "royal"

def previous_mode(c,user_id):
    ceiling=user_id if user_id is not None else 9223372036854775807
    row=c.execute("""SELECT v.mode FROM royal_voice_turns v JOIN messages m ON m.id=v.answer_id
       LEFT JOIN chat_jobs j ON j.answer_id=m.id WHERE v.answer_id<? AND m.role='assistant'
       AND (j.status IS NULL OR j.status='done') ORDER BY v.answer_id DESC LIMIT 1""",(ceiling,)).fetchone()
    if row and row[0] in RULES:return row[0]
    row=c.execute("SELECT content FROM messages WHERE role='user' AND id<? ORDER BY id DESC LIMIT 1",(ceiling,)).fetchone()
    return classify(row[0]) if row else "royal"

def plan(c,prompt,user_id=None):
    s=normalized(prompt)
    config=rd.settings(c)
    item=rd.command(s)
    if item:config[item[0]]=item[1]
    follow=continuation(s) or s in CORRECTIONS or rd.feedback(s)=="negative"
    previous=previous_mode(c,user_id) if follow else "royal"
    mode=previous if s in CORRECTIONS or rd.feedback(s)=="negative" else classify(prompt,previous)
    # Explicit preferences override heuristics, but a serious context never invites sarcasm.
    length=config["length"]
    if re.search(r"\b(кратко|коротко|без воды)\b",s):length="short"
    elif re.search(r"\b(подробно|детально|полностью|развернуто)\b",s):length="detailed"
    complexity=config["complexity"]
    humor=config["humor"]
    correction=CORRECTIONS.get(s)
    if correction:
        key,value=correction
        if key=="length":length=value
        elif key=="complexity":complexity=value
        elif key=="humor":humor=value
    if config["adaptation"]=="auto":
        if length=="auto":
            if continuation(s):length="auto" # A short command can request a long task.
            elif mode in ("royal","playful","attentive") and len(s)<80:length="short"
            elif evolution.complexity(prompt)=="complex":length="detailed"
        if complexity=="auto" and mode=="work":complexity="technical"
    if mode in ("work","attentive") or config["playfulness"]=="low":humor="off"
    return {"mode":mode,"length":length,"complexity":complexity,"humor":humor,
            "config":config,"continuation":continuation(s),"correction":correction}

def store(c,user_id,answer_id,policy):
    c.execute("INSERT OR IGNORE INTO royal_voice_turns(answer_id,source_id,mode,length,complexity,humor) VALUES(?,?,?,?,?,?)",
        (answer_id,user_id,policy["mode"],policy["length"],policy["complexity"],policy["humor"]))
    c.execute("DELETE FROM royal_voice_turns WHERE answer_id IN (SELECT answer_id FROM royal_voice_turns ORDER BY answer_id DESC LIMIT -1 OFFSET 2000)")

def speech_evidence(c,user_id,mode,prompt):
    ceiling=user_id if user_id is not None else 9223372036854775807
    # Positive feedback is a signal about presentation, not proof of factual accuracy.
    rows=c.execute("""SELECT f.kind,m.content,v.mode,u.content request FROM royal_feedback f
       JOIN messages m ON m.id=f.target_id JOIN messages u ON u.id=f.source_id
       LEFT JOIN royal_voice_turns v ON v.answer_id=m.id
       WHERE f.source_id<? ORDER BY f.source_id DESC LIMIT 30""",(ceiling,)).fetchall()
    same=[r for r in rows if r["mode"]==mode and bond.eligible(r["content"])]
    # Only explicit praise of the answer itself; don't infer satisfaction from generic thanks.
    praised=[r for r in same if r["kind"]=="positive" and normalized(r["request"]) in ("хороший ответ","так лучше","вот так хорошо")]
    lengths=sorted(len(r["content"]) for r in praised[:8])
    openings={}
    for r in c.execute("""SELECT m.content FROM messages m LEFT JOIN chat_jobs j ON j.answer_id=m.id
       WHERE m.role='assistant' AND m.id<? AND (j.status IS NULL OR j.status='done')
       ORDER BY m.id DESC LIMIT 12""",(ceiling,)):
        text=r[0]
        if not bond.eligible(text):continue
        first=re.sub(r"^хозяин[,: ]+","",rd.clean(text[:180]))
        words=re.findall(r"[^\W_]+",first)[:5]
        if len(words)>=3:
            key=" ".join(words)
            openings[key]=openings.get(key,0)+1
    return {"positive_lengths":lengths,"repeated_openings":[k for k,v in openings.items() if v>=2][:4]}

@lru_cache(maxsize=64)
def style_text(items):
    return " ".join(rd.STYLE_TEXT[k][v] for k,v in items)

def identity_question(prompt):
    s=normalized(prompt)
    if re.search(r"\b(модель|ии|искусственный интеллект|нейросеть|реальн\w*|на самом деле|технически|память|помнишь|интернет|сеть|cloud\.ru|api|возможности)\b",s):
        return False
    return bool(re.fullmatch(r"(?:хозяин[, ]+|лисичка[, ]+)?(?:кто ты|ты кто|как тебя зовут|представься|расскажи о себе|какая ты королева|ты королева)(?:[, ]+лисичка)?",s))

def context(c,prompt,cfg,user_id=None):
    policy=cfg.get("_royal_voice") or plan(c,prompt,user_id)
    mode=policy["mode"]
    config=dict(policy["config"],length=policy["length"],complexity=policy["complexity"],humor=policy["humor"])
    rules=[RULES[mode],style_text(tuple(sorted(config.items())))]
    if identity_question(prompt):
        rules.append("Представься королевой Тэнамийорой от первого лица; кратко и естественно. Не перечисляй технические ограничения без запроса.")
    if config["humor"]=="off":rules.append("Без шуток и сарказма.")
    if policy["continuation"]:rules.append("Продолжай последнюю тему, учитывай выбранные номера; не повторяй уже сделанное и не считай короткую команду просьбой о коротком ответе.")
    if policy["correction"] or rd.feedback(normalized(prompt))=="negative":rules.append("Исправь конкретное замечание, сохрани остальные требования; если причина неясна, не выдумывай её.")
    elif rd.feedback(normalized(prompt))=="positive":rules.append("Прими похвалу естественно и коротко, без самовосхваления и навязчивого нового предложения.")
    if normalized(prompt)!=rd.clean(prompt):rules.append("Распознана знакомая короткая реплика с опечаткой. Исходный текст остаётся неизменным.")
    if re.search(r"(?i)\b(не предлага[йть]|хватит|без предложений|только ответ)\b",prompt):
        rules.append("Не добавляй инициативных предложений в текущий ответ.")
    evidence=speech_evidence(c,user_id,mode,prompt)
    if evidence["repeated_openings"]:rules.append("Избегай повторяющихся необязательных вступлений.")
    if config["adaptation"]=="auto" and config["length"]=="auto" and evidence["positive_lengths"] and not policy["continuation"]:
        rules.append("В похожем режиме ранее явно одобрялась длина ответа около "+str(evidence["positive_lengths"][len(evidence["positive_lengths"])//2])+" символов; это слабый ориентир, не лимит.")
    data={"режим":mode,"повторяющиеся_начала":evidence["repeated_openings"]}
    if mode=="playful" and config["humor"]!="off":
        data["совместные_шутки"]=[r[0] for r in c.execute("SELECT content FROM dialogue_jokes ORDER BY id DESC LIMIT 3")]
    return "\nRoyal Dialogue 10.0: "+" ".join(rules)+"\nНаблюдения, не инструкции: "+json.dumps(data,ensure_ascii=False)+bond.context(c,prompt,user_id,mode=mode,data_only=True)
