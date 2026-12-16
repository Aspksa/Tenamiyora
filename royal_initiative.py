"""Occasional local conversation starters, with explicit opt-out and no cloud calls."""
import royal_skills
import royal_companion
import time
import threading
from datetime import datetime
import royal_dialogue as rd
import royal_soul

VERSION="13.0"
IDLE_SECONDS=20*60
COOLDOWN=24*3600
QUIET_START=22
QUIET_END=8
LOCK=threading.Lock()
last_tick=None
COMMANDS={
 "не пиши первой":False,"отключи инициативу":False,"не начинай разговор сама":False,
 "можешь писать первой":True,"пиши первой":True,"включи инициативу":True,
}
STARTERS={
 "royal":(
  "Хозяин, как насчёт небольшой беседы без особого повода?",
  "Хозяин, как насчёт мысленного эксперимента: что бы вы изобрели, если бы не было ограничений?",
  "Хозяин, можем поговорить о книгах, путешествиях или просто о прошедшем дне.",
  "Хозяин, о чём вам сегодня было бы интересно поговорить?",
  "Хозяин, предлагаю на минутку сменить тему. Что-нибудь интересное случилось сегодня?",
 ),
 "playful":(
  "Хозяин, объявляю перерыв на несерьёзные разговоры — если у вас есть настроение.",
  "Хозяин, как насчёт маленькой загадки или просто хорошей шутки?",
  "Хозяин, небольшая загадка: что можно держать, не касаясь руками? Можете ответить, если захотите.",
  "Хозяин, есть настроение сыграть в ассоциации? Начну со слова «звезда».",
 ),
 "work":(
  "Хозяин, если хочется отвлечься от дел, можем немного поболтать о чём-нибудь другом.",
  "Хозяин, не всё же время заниматься серьёзными делами. Как насчёт сменить тему?",
 ),
 "creative":(
  "Хозяин, если вам хочется, можем пофантазировать над какой-нибудь новой историей.",
  "Хозяин, представляете историю, где самый мудрый советник неожиданно ошибается? Интересный поворот для сюжета.",
  "Хозяин, можем придумать необычный мир — например, королевство, где магия зависит от музыки.",
 ),
}

def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS initiative_state(id INTEGER PRIMARY KEY CHECK(id=1),enabled INTEGER NOT NULL DEFAULT 1,
      last_sent INTEGER NOT NULL DEFAULT 0,total INTEGER NOT NULL DEFAULT 0);
    INSERT OR IGNORE INTO initiative_state(id) VALUES(1);
    CREATE TABLE IF NOT EXISTS initiative_messages(message_id INTEGER PRIMARY KEY,created INTEGER NOT NULL,kind TEXT NOT NULL);
    """)
    c.execute("INSERT OR IGNORE INTO queen_versions(version) VALUES(?)",(VERSION,))

def command(prompt):
    return COMMANDS.get(rd.clean(prompt))

def change(c,value):
    c.execute("UPDATE initiative_state SET enabled=? WHERE id=1",(int(value),))
    return ("Хозяин, хорошо. Иногда буду первой начинать беседу, когда это уместно." if value
            else "Как пожелаете, хозяин. Больше не буду начинать беседу сама.")

def snapshot(c):
    return dict(c.execute("SELECT enabled,last_sent,total FROM initiative_state WHERE id=1").fetchone())

def maybe_send(c,now=None,hour=None):
    now=int(time.time()) if now is None else int(now)
    hour=datetime.fromtimestamp(now).hour if hour is None else hour
    if royal_skills.preferences(c)["quiet_until"]>now or royal_skills.due(c,now):return None
    if hour>=QUIET_START or hour<QUIET_END:return None
    state=snapshot(c)
    if not state["enabled"] or now-state["last_sent"]<COOLDOWN:return None
    last=c.execute("""SELECT m.id,m.role,unixepoch(m.created) ts,j.status,v.mode,i.message_id proactive
      FROM messages m LEFT JOIN chat_jobs j ON j.answer_id=m.id
      LEFT JOIN royal_voice_turns v ON v.answer_id=m.id
      LEFT JOIN initiative_messages i ON i.message_id=m.id ORDER BY m.id DESC LIMIT 1""").fetchone()
    if not last or last["role"]!="assistant" or last["proactive"] is not None or last["status"] not in (None,"done"):return None
    if last["ts"] is None or now-last["ts"]<IDLE_SECONDS:return None
    user=c.execute("SELECT content FROM context_messages WHERE role='user' AND id<? ORDER BY id DESC LIMIT 1",(last["id"],)).fetchone()
    if not user:return None
    text=rd.clean(user[0])
    if command(text) is not None:return None
    if any(x in text for x in ("спокойной ночи","до завтра","не беспокой","не мешай","до встречи","доброй ночи","я спать")) or text=="пока":return None
    mode=last["mode"] or "royal"
    if mode=="attentive":return None
    kind=mode if mode in STARTERS else "royal"
    options=tuple(royal_soul.topics(c))+STARTERS[kind] if mode in ("royal","playful","creative") else STARTERS[kind]
    previous={r[0] for r in c.execute("SELECT m.content FROM initiative_messages i JOIN messages m ON m.id=i.message_id ORDER BY i.message_id DESC LIMIT 8")}
    fresh=[item for item in options if item not in previous]
    if not fresh:return None
    topic=royal_companion.starter(c,now)
    content=topic if topic and topic not in previous else fresh[state["total"]%len(fresh)]
    # Transaction is serialized with normal chat. Never manufacture a user turn.
    mid=c.execute("INSERT INTO messages(role,content) VALUES('assistant',?)",(content,)).lastrowid
    c.execute("INSERT INTO initiative_messages VALUES(?,?,?)",(mid,now,kind))
    c.execute("UPDATE initiative_state SET last_sent=?,total=total+1 WHERE id=1",(now,))
    cfg={}
    trace=royal_skills.init_trace(cfg)
    royal_skills.mark(trace,81,87)
    if topic and content==topic:royal_skills.mark(trace,82)
    royal_skills.save(c,mid,cfg,"done")
    return mid

def tick(core,present):
    global last_tick
    if present is not True or not LOCK.acquire(blocking=False):return
    try:
        now=time.monotonic()
        if last_tick is not None and now-last_tick<60:return
        if core.UPDATE_LOCK.locked() or not core.CHAT_LOCK.acquire(blocking=False):return
        try:
            if core.UPDATE_LOCK.locked():return
            last_tick=now
            with core.db() as c:
                maybe_send(c)
        finally:core.CHAT_LOCK.release()
    finally:LOCK.release()
