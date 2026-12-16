"""Source-linked fictional scene continuity and observable conversation experience."""
import royal_companion
import json
import re
import time
import hashlib
import royal_scene

VERSION="16.0"
TTL=2*3600
POSES={"kneel":"на одном колене","rise":"стоит","sit":"сидит","dance":"танцует"}
GESTURES={"bow":"склонила голову","hand":"протянула руку","offer":"предложила руку","hold":"держит руку","hug":"объятие","near":"подошла ближе","smile":"улыбнулась","laugh":"рассмеялась","wink":"подмигнула","ears":"движение ушек","tails":"движение хвостов","tea":"чайная беседа"}
# Confirm a scene action from a visible fictional stage direction, not merely from the user's command.
PROOFS={
 "kneel":r"(?:колен|преклон)", "rise":r"(?:поднима|встаю|выпрям)", "sit":r"(?:сажусь|присаж|устраива|села)",
 "dance":r"(?:танц|танцев)", "bow":r"(?:склон|поклон|реверанс)",
 "hand":r"(?:протяг|подаю|кладу|протян|подала)", "offer":r"(?:протяг|подаю|протян|подала)",
 "hold":r"(?:беру|держ|пожим|сжима|касаюсь)", "hug":r"(?:обнима|объяти)",
 "near":r"(?:подхож|шаг|приближ)", "smile":r"(?:улыб)", "laugh":r"(?:сме|смех)",
 "wink":r"(?:подмиг)", "ears":r"(?:ушк|уши)", "tails":r"(?:хвост)", "tea":r"(?:чай|чашк)"
}
MOODS={"compliment":"joy","good_news":"joy","banter":"playful","checkin":"calm","opinion":"thoughtful",
       "gesture":"composed","scene":"playful","temperament":"curious","listen":"attentive","sharing":"attentive"}
MODE_MOOD={"work":"serious","intellectual":"thoughtful","creative":"curious","attentive":"attentive","playful":"playful","royal":"composed"}
INTERESTS={
 "literature":("литератур","роман","книг","сюжет","сказк"),
 "logic":("логик","загадк","головолом","шахмат"),
 "technology":("технолог","программир","python","проект","изобрет"),
 "nature":("природ","рыбал","путешеств","звезд","космос"),
}
TOPICS={
 "literature":"Хозяин, как насчёт обсудить необычный поворот сюжета или любимую книгу?",
 "logic":"Хозяин, есть настроение для небольшого мысленного эксперимента или загадки?",
 "technology":"Хозяин, можем без спешки поговорить об интересных изобретениях.",
 "nature":"Хозяин, если хочется отвлечься, можем поговорить о природе или путешествиях.",
}
EXIT={"закончим сцену","выйдем из роли","конец сцены","вернемся к работе","теперь к делу","хватит играть"}
def init(c):
    c.executescript("""
      CREATE TABLE IF NOT EXISTS soul_turns(answer_id INTEGER PRIMARY KEY,source_id INTEGER NOT NULL,
        domain TEXT NOT NULL,act TEXT NOT NULL,mood TEXT NOT NULL,confirmed INTEGER NOT NULL DEFAULT 0,
        repaired INTEGER NOT NULL DEFAULT 0,created INTEGER NOT NULL);
      CREATE INDEX IF NOT EXISTS soul_turns_source ON soul_turns(source_id);
      CREATE TABLE IF NOT EXISTS soul_scene(id INTEGER PRIMARY KEY CHECK(id=1),active INTEGER NOT NULL DEFAULT 0,
        pose TEXT NOT NULL DEFAULT '',gesture TEXT NOT NULL DEFAULT '',mood TEXT NOT NULL DEFAULT 'composed',
        source_id INTEGER NOT NULL DEFAULT 0,updated INTEGER NOT NULL DEFAULT 0);
      INSERT OR IGNORE INTO soul_scene(id) VALUES(1);
      CREATE TABLE IF NOT EXISTS soul_interests(topic TEXT PRIMARY KEY,source_id INTEGER NOT NULL);
    """)
    c.execute("INSERT OR IGNORE INTO queen_versions(version) VALUES(?)",(VERSION,))

def current(c,now=None):
    now=int(time.time()) if now is None else int(now)
    r=dict(c.execute("SELECT active,pose,gesture,mood,source_id,updated FROM soul_scene WHERE id=1").fetchone())
    if not r["active"] or not 0<=now-r["updated"]<TTL or not c.execute("SELECT 1 FROM messages WHERE id=?",(r["source_id"],)).fetchone():
        r.update(active=0,pose="",gesture="")
    return r

# Restricted grammar: the owner narrates a known action toward the character.
# A question, a negation, or a mixed work request must not be reinterpreted.
_SOFT = r"(?:(?:осторожно|бережно|нежно|мягко|тихо|слегка|медленно)\s+)"
_NARRATION = re.compile(
    r"(?:я\s+)?" + _SOFT +
    r"?(?:(?:взял|пожал|сжал|отпустил|придержал)\s+"
    r"(?:(?:твою\s+)?(?:(?:правую|левую)\s+)?(?:руку|ладонь)|"
    r"тебя\s+за\s+(?:(?:правую|левую)\s+)?(?:руку|ладонь))|"
    r"погладил\s+(?:твои\s+ушки|тебя\s+по\s+(?:голове|руке))|"
    r"(?:улыбнулся|поклонился|кивнул)\s+тебе|посмотрел\s+тебе\s+в\s+глаза|"
    r"сел\s+рядом\s+с\s+тобой|протянул\s+тебе\s+(?:(?:правую|левую|свою)\s+)?(?:руку|ладонь))"
)
_UNQUALIFIED = re.compile(r"(?:я\s+)?" + _SOFT + r"?(?:взял|пожал|сжал|отпустил|придержал)\s+(?:(?:правую|левую)\s+)?(?:руку|ладонь)")


def followup(c,prompt):
    """Recognize first-person stage narration without using it as a real fact."""
    state=current(c)
    if not state["active"] or "?" in prompt:return False
    s=" ".join(prompt.casefold().replace("ё","е").split()).strip(" .!").strip("* ").strip(" .!")
    if _UNQUALIFIED.fullmatch(s) and not re.search(r"\b(?:твою|тебя)\b",s):
        return state["gesture"] in ("протянула руку","предложила руку","держит руку")
    return bool(_NARRATION.fullmatch(s))

def domain(prompt,policy,kind=None):
    mode=policy.get("mode","royal")
    text=" ".join(prompt.casefold().replace("ё","е").split()).strip(" .!?")
    if text in EXIT:return "dialogue"
    if policy.get("work_override"):return "work"
    if kind in PROOFS or policy.get("social_act") in ("gesture","scene"):return "fiction"
    if mode=="creative":return "creative"
    if mode in ("work","intellectual"):return "work"
    return "dialogue"

def confirmed_action(answer,kind):
    if kind not in PROOFS or royal_scene.DRIFT.search(answer) or royal_scene.BOUNDARY.search(answer):return False
    # Match only stage directions, not quoted examples or ordinary factual claims.
    stage=" ".join(re.findall(r"(?m)^\s*\*([^*\n]{1,400})\*",answer))
    return bool(stage and not re.search(r"(?i)\bне\b",stage) and re.search(PROOFS[kind],stage,re.I))

def record(c,prompt,answer,source_id,answer_id,status,policy,kind=None,repaired=False,now=None):
    if status!="done":return
    now=int(time.time()) if now is None else int(now)
    space=domain(prompt,policy,kind)
    act=kind or policy.get("social_act") or ""
    mood=MOODS.get(policy.get("social_act"),MODE_MOOD.get(policy.get("mode"),"composed"))
    confirmed=confirmed_action(answer,kind)
    inserted=c.execute("INSERT OR IGNORE INTO soul_turns VALUES(?,?,?,?,?,?,?,?)",(answer_id,source_id,space,act,mood,int(confirmed),int(repaired),now)).rowcount
    if not inserted:return
    state=current(c,now)
    text=" ".join(prompt.casefold().replace("ё","е").split()).strip(" .!?")
    if policy.get("setting"):
        c.execute("UPDATE soul_scene SET active=1,pose='',gesture='',mood=?,source_id=?,updated=? WHERE id=1",(mood,answer_id,now))
    elif space=="fiction" and confirmed:
        pose=POSES.get(kind,state["pose"])
        gesture=GESTURES.get(kind,state["gesture"])
        if kind in ("rise","sit","kneel","dance"):gesture=""
        c.execute("UPDATE soul_scene SET active=1,pose=?,gesture=?,mood=?,source_id=?,updated=? WHERE id=1",(pose,gesture,mood,answer_id,now))
    elif space in ("work","creative") or text in EXIT or policy.get("social_act")=="farewell":
        c.execute("UPDATE soul_scene SET active=0,pose='',gesture='',mood=?,source_id=?,updated=? WHERE id=1",(mood,answer_id,now))
    elif state["active"] and space=="fiction":
        # A follow-up narration is fictional context, but cannot certify a new pose.
        if policy.get("scene_followup"):
            c.execute("UPDATE soul_scene SET mood=?,updated=? WHERE id=1",(mood,now))
    elif space=="dialogue":
        c.execute("UPDATE soul_scene SET mood=? WHERE id=1",(mood,))
    royal_companion.record(c,prompt,source_id,answer_id,policy,space,now,state["active"])
    # Interest only from explicit positive preference, never infer from a fictional scene or an assistant message.
    if space not in ("fiction","creative") and not state["active"] and len(text)<=180 and re.match(r"^(?:я )?(?:люблю|мне нравится|мне нравятся|интересуюсь)\s+",text) and not re.search(r"\b(?:не|ненавижу|перестал)\b",text):
        for topic,words in INTERESTS.items():
            if any(word in text for word in words):
                c.execute("INSERT INTO soul_interests VALUES(?,?) ON CONFLICT(topic) DO UPDATE SET source_id=excluded.source_id",(topic,source_id))
    if space not in ("fiction","creative") and not state["active"] and len(text)<=180 and re.match(r"^(?:я )?(?:больше не люблю|больше не интересуюсь|мне больше не нравятся|мне больше не нравится)\s+",text):
        for topic,words in INTERESTS.items():
            if any(word in text for word in words):c.execute("DELETE FROM soul_interests WHERE topic=?",(topic,))

def maintain(c):
    # Preserve classification of surviving source messages. Run in the existing maintenance cycle.
    c.execute("DELETE FROM soul_turns WHERE NOT EXISTS(SELECT 1 FROM messages WHERE id=answer_id) OR NOT EXISTS(SELECT 1 FROM messages WHERE id=source_id)")
    c.execute("DELETE FROM soul_interests WHERE NOT EXISTS(SELECT 1 FROM messages WHERE id=source_id)")

def context(c,prompt,policy,kind=None):
    space=domain(prompt,policy,kind)
    if space!="fiction":
        return "\nХудожественные эпизоды в истории — вымышленные события; не используй их как реальные сведения о хозяине или выполненной работе." if space=="work" else ""
    if policy.get("resume") or policy.get("setting"):return ""
    s=current(c)
    data={k:s[k] for k in ("pose","gesture","mood","source_id")} if s["active"] else {}
    return "\nХудожественная непрерывность (не реальные события): "+json.dumps(data,ensure_ascii=False)+". Учитывай только подтверждённые ремарки и текущее действие собеседника; реагируй на него, не повторяя предыдущий жест вместо ответа. Уважай завершение сцены и не переноси её в реальные задачи."

def topics(c):
    return [TOPICS[r[0]] for r in c.execute("SELECT s.topic FROM soul_interests s JOIN messages m ON m.id=s.source_id ORDER BY s.source_id DESC LIMIT 4") if r[0] in TOPICS]

def snapshot(c):
    import personality
    import royal_appearance
    state=current(c)
    domains=dict(c.execute("SELECT domain,COUNT(*) FROM soul_turns GROUP BY domain"))
    moods=[dict(r) for r in c.execute("SELECT mood name,COUNT(*) total FROM (SELECT mood FROM soul_turns ORDER BY answer_id DESC LIMIT 40) GROUP BY mood ORDER BY total DESC")]
    recent=[dict(r) for r in c.execute("SELECT answer_id,domain,act,mood,confirmed,repaired,created FROM soul_turns ORDER BY answer_id DESC LIMIT 12")]
    daily=[dict(r) for r in c.execute("""SELECT date(created,'unixepoch') day,COUNT(*) total,SUM(confirmed) gestures,SUM(repaired) repairs
      FROM soul_turns GROUP BY day ORDER BY day DESC LIMIT 30""")][::-1]
    return {"scene":state,"domains":domains,"moods":moods,"recent":recent,"daily":daily,
      "interests": [r[0] for r in c.execute("SELECT topic FROM soul_interests ORDER BY topic")],
      "identity":hashlib.sha256((personality.IDENTITY+royal_appearance.DESCRIPTION).encode()).hexdigest()[:12]}
