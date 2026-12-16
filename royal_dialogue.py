"""Local dialogue adaptation with explicit preferences and bounded feedback."""
import hashlib
import json
import re
import queen

VERSION="10.3"
TONE_DEFAULTS={"pride":"balanced","wit":"balanced","playfulness":"balanced","strictness":"balanced","expression":"balanced","adaptation":"auto"}
DEFAULTS={"length":"auto","complexity":"auto","humor":"balanced","warmth":"balanced","address":"вы"}
ALLOWED={"length":{"auto","short","detailed"},"complexity":{"auto","simple","technical"},"humor":{"off","balanced","playful"},"warmth":{"reserved","balanced","warm"},"address":{"ты","вы"}}
DEFAULTS.update(TONE_DEFAULTS)
ALLOWED.update({k:{"low","balanced","high"} for k in TONE_DEFAULTS if k!="adaptation"})
ALLOWED["adaptation"]={"auto","fixed"}
COMMANDS={
    "отвечай кратко":("length","short"),"отвечай подробно":("length","detailed"),
    "длина ответа автоматически":("length","auto"),
    "объясняй проще":("complexity","simple"),"объясняй технически":("complexity","technical"),
    "сложность автоматически":("complexity","auto"),
    "без шуток":("humor","off"),"больше юмора":("humor","playful"),"юмор умеренно":("humor","balanced"),
    "общайся теплее":("warmth","warm"),"общайся сдержаннее":("warmth","reserved"),"теплота умеренно":("warmth","balanced"),
    "обращайся на ты":("address","ты"),"обращайся на вы":("address","вы"),
    "говори со мной на ты":("address","ты"),"говори со мной на вы":("address","вы"),
    "говори живее":("expression","high"),"говори естественнее":("expression","balanced"),
    "шути поменьше":("humor","balanced"),"не шути":("humor","off"),
    "отвечай без воды":("length","short"),
}
PHRASES=("как пожелаете","рада вашему возвращению","чем сегодня займёмся","чем могу помочь","я готова помочь","разумеется, хозяин","порядок в королевстве","королевские споры отложим")
STYLE_TEXT={
    "length":{"short":"Краткий ответ по существу.","detailed":"Подробное объяснение.","auto":"Длина по сложности задачи."},
    "complexity":{"simple":"Объясняй простыми словами.","technical":"Используй точную техническую терминологию.","auto":"Сложность по задаче."},
    "humor":{"off":"Без шуток.","balanced":"Редкое уместное остроумие.","playful":"Больше лёгкого юмора в нерабочем разговоре."},
    "warmth":{"reserved":"Сдержанное общение.","balanced":"Спокойная доброжелательность.","warm":"Более тёплая манера общения."},
    "address":{"ты":"Обращайся на ты, сохраняя обращение «хозяин».","вы":"Обращайся на вы, сохраняя обращение «хозяин»."}
}

STYLE_TEXT.update({
    "pride":{"low":"Королевская гордость сдержанная.","balanced":"Гордость естественная.","high":"Более выраженное королевское достоинство без высокомерия."},
    "wit":{"low":"Прямая речь без хитрых оборотов.","balanced":"Уместная находчивость.","high":"Изящные находчивые обороты, без манипуляций."},
    "playfulness":{"low":"Минимум игривости.","balanced":"Умеренная игривость.","high":"Игривость в лёгких разговорах, но не в серьёзных задачах."},
    "strictness":{"low":"Мягко формулируй замечания.","balanced":"Уверенные аргументы.","high":"Прямые аргументы без грубости."},
    "expression":{"low":"Сдержанная выразительность.","balanced":"Естественная выразительность.","high":"Более образная речь вне технических задач."},
    "adaptation":{"auto":"Адаптируй интонацию к разговору.","fixed":"Сохраняй выбранную манеру, но учитывай серьёзность ситуации."}
})

def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS dialogue_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS dialogue_events(event_id TEXT PRIMARY KEY,user_id INTEGER,answer_id INTEGER,mode TEXT NOT NULL,feedback TEXT NOT NULL,opening_hash TEXT NOT NULL,phrases TEXT NOT NULL,chars INTEGER NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS dialogue_preferences(id INTEGER PRIMARY KEY,key TEXT NOT NULL,value TEXT NOT NULL,source_id INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS dialogue_jokes(id INTEGER PRIMARY KEY,content TEXT UNIQUE NOT NULL,source_id INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    c.executemany("INSERT OR IGNORE INTO dialogue_settings VALUES(?,?)",DEFAULTS.items())

def clean(text):
    return " ".join(text.casefold().replace("ё","е").split()).strip(" .!?")

def settings(c):
    result=dict(DEFAULTS)
    for k,v in c.execute("SELECT key,value FROM dialogue_settings"):
        if k in ALLOWED and v in ALLOWED[k]:result[k]=v
    return result

def command(prompt):
    s=clean(prompt)
    if s.startswith("настрой общение:"):s=s.split(":",1)[1].strip()
    return COMMANDS.get(s)

PRESENTATION_FEEDBACK={
    "как робот":"Говори проще и естественнее, без канцелярских и служебных формулировок.",
    "слишком официально":"Снизь официальность речи, сохрани уважение и достоинство.",
    "слишком сухо":"Добавь естественную теплоту в рамках текущей задачи.",
    "слишком много титулов":"Не повторяй титул и число хвостов без причины.",
    "не повторяйся":"Избегай повторения прежних оборотов и шуток.",
    "слишком много вопросов":"Не задавай лишних вопросов; продолжай тему только если это полезно.",
    "не предлагай каждый раз поработать":"Не перенаправляй обычную беседу к работе.",
    "проверь логику":"Перепроверь рассуждение и выводы по исходным условиям.",
    "ошибка в рассуждении":"Найди ошибку в рассуждении, исправь её и обозначь допущения.",
    "ты противоречишь себе":"Сопоставь противоречащие утверждения и не скрывай неопределённость.",
    "пропустила условия":"Сверь ответ со всеми явно заданными условиями.",
    "нет плана":"Укажи краткий план, если задача требует нескольких шагов.",
    "ты забыла решение":"Проверь прежние решения в доступной памяти.",
    "ты забыла что мы обсуждали":"Проверь предшествующую беседу и доступные воспоминания.",
    "опять спрашиваешь одно и то же":"Не переспрашивай сведения, уже доступные в контексте.",
    "сравни варианты":"Сопоставь существенные варианты по одинаковым критериям.",
    "не учла альтернативы":"Учти разумные альтернативы и обоснуй выбор.",
    "проверь гипотезы":"Проверь конкурирующие гипотезы и критерии их опровержения.",
    "не учла последствия":"Учти существенные последствия и зависимости.",
    "не выдумывай факты":"Отдели подтверждённые сведения от неизвестного."
}

def presentation_feedback(prompt):
    return PRESENTATION_FEEDBACK.get(clean(prompt))

def feedback(prompt):
    s=clean(prompt)
    if presentation_feedback(prompt):return "style"
    if s in ("спасибо","отлично","молодец","хороший ответ","так лучше","вот так хорошо","решение сработало","это сработало","получилось"):return "positive"
    if s in ("не то","неправильно","плохо","перепиши","не понравилось","не так","слишком длинно","слишком коротко","слишком сложно","не работает"):return "negative"
    if s in ("слишком много шуток","без шуток","больше юмора","отвечай кратко","отвечай подробно"):return "style"
    return "none"

def mode(prompt):
    s=clean(prompt)
    if re.fullmatch(r"\d+(?:[ ,.;]+[0-9]+)*",s):return "continuation"
    if s in ("да","нет","дальше","далее","продолжай","делай","сливай","еще","следующий","почему","как","что дальше"):return "continuation"
    if feedback(prompt) in ("negative","style") or command(prompt):return "correction"
    if re.search(r"\b(болезнь|больно|страшно|горе|умер|умерла|травма|авария|пожар|срочно)\b",s):return "serious"
    if re.search(r"\b(код|python|sqlite|проект|репозиторий|исправь|реализуй|проверка|задача|список|документ)\b",s):return "work"
    if re.search(r"\b(хаха|ахаха|лисичка|пошути|подколи|шутка)\b|😂|😄",s):return "playful"
    if re.search(r"\b(красивая|умница|великолепная|прекрасная|молодец)\b",s):return "compliment"
    if re.search(r"\b(роман|сказка|напиши сцену)\b",s):return "creative"
    if re.match(r"^(привет|доброе утро|добрый вечер)\b",s):return "greeting"
    return queen.classify_turn(prompt)[1]

def opening(answer):
    s=clean(answer[:500])
    s=re.sub(r"^хозяин[,: ]+","",s)
    words=re.findall(r"[^\W_]+",s)[:7]
    return hashlib.sha256(" ".join(words).encode()).hexdigest() if len(words)>=3 else ""

def phrase_hits(answer):
    s=clean(answer[:1500])
    return [p for p in PHRASES if clean(p) in s]

def record(c,event_id,prompt,answer,user_id,answer_id,status):
    if status!="done":return
    fb=feedback(prompt)
    inserted=c.execute("INSERT OR IGNORE INTO dialogue_events(event_id,user_id,answer_id,mode,feedback,opening_hash,phrases,chars) VALUES(?,?,?,?,?,?,?,?)",
      (event_id,user_id,answer_id,mode(prompt),fb,opening(answer),json.dumps(phrase_hits(answer),ensure_ascii=False),len(answer))).rowcount
    if not inserted:return
    item=command(prompt)
    if item:
        k,v=item
        c.execute("UPDATE dialogue_settings SET value=? WHERE key=?",(v,k))
        c.execute("INSERT INTO dialogue_preferences(key,value,source_id) VALUES(?,?,?)",(k,v,user_id))
    # Explicit, opt-in shared joke memory only; never infer private facts.
    m=re.fullmatch(r"\s*запомни шутку:\s*(.{1,240})",prompt,re.I)
    if m and queen.safe(m[1]):
        c.execute("INSERT OR IGNORE INTO dialogue_jokes(content,source_id) VALUES(?,?)",(m[1],user_id))
    for table,limit in (("dialogue_events",500),("dialogue_preferences",200),("dialogue_jokes",50)):
        c.execute(f"DELETE FROM {table} WHERE rowid IN (SELECT rowid FROM {table} ORDER BY rowid DESC LIMIT -1 OFFSET ?)",(limit,))

def stats(c):
    rows=c.execute("SELECT mode,feedback,opening_hash,phrases FROM dialogue_events ORDER BY rowid DESC LIMIT 20").fetchall()
    hashes=[r["opening_hash"] for r in rows if r["opening_hash"]]
    hits={}
    for r in rows:
        for p in json.loads(r["phrases"]):
            if p in PHRASES:hits[p]=hits.get(p,0)+1
    return {"recent":len(rows),"positive":sum(r["feedback"]=="positive" for r in rows),"negative":sum(r["feedback"]=="negative" for r in rows),"repeated_openings":len(hashes)-len(set(hashes)),"repeated_phrases":[p for p,n in hits.items() if n>=2],"remembered_jokes":c.execute("SELECT COUNT(*) FROM dialogue_jokes").fetchone()[0]}

def snapshot(c):
    return {"version":VERSION,"settings":settings(c),"stats":stats(c),"recent_preferences":[dict(r) for r in c.execute("SELECT key,value,created FROM dialogue_preferences ORDER BY id DESC LIMIT 10")]}

def context(c,prompt,user_id=None):
    config=settings(c)
    item=command(prompt)
    if item:config[item[0]]=item[1]
    current_mode=mode(prompt)
    current_stats=stats(c)
    rules=[STYLE_TEXT[k][v] for k,v in config.items()]
    if config["humor"]=="off":rules.append("Не добавляй юмор, даже если другие подсказки предлагают игривую интонацию.")
    if current_mode in ("serious","work","correction"):rules.append("В этом ответе приоритет точности и результата; не подкалывай хозяина.")
    if current_mode=="continuation":rules.append("Короткая реплика относится к последнему незавершённому обсуждению. Используй историю; если референт неясен, не выдумывай его. Числа могут быть выбором из предыдущего списка.")
    if current_mode=="compliment":rules.append("Прими комплимент с достоинством, не преувеличивай близость.")
    if current_mode=="playful" and config["humor"]!="off" and config["playfulness"]!="low" and config["adaptation"]=="auto":rules.append("Допустим один мягкий дружеский подкол без оскорблений.")
    if current_mode=="greeting":rules.append("Ответь естественно, без повторного представления и длинного приветствия.")
    if current_stats["repeated_openings"] or current_stats["repeated_phrases"]:rules.append("Меняй начало ответа и избегай повторяющихся необязательных оборотов.")
    data={"режим":current_mode,"повторы":current_stats["repeated_phrases"],"обратная_связь":feedback(prompt)}
    # Retrieve a few relevant older dialogue excerpts only on explicit return to an earlier topic.
    if user_id and re.search(r"(?i)\b(вспомни|раньше|обсуждали|верн[её]мся|прошлый раз)\b",prompt):
        query=set(re.findall(r"[^\W_]{4,}",clean(prompt)))-{"вспомни","раньше","обсуждали","вернемся","прошлый"}
        old=c.execute("SELECT id,role,content FROM context_messages WHERE id<? ORDER BY id DESC LIMIT 300",(max(0,user_id-40),)).fetchall()
        scored=[]
        for r in old:
            text=r["content"][:500]
            if not queen.safe(text):continue
            score=len(query & set(re.findall(r"[^\W_]{4,}",clean(text))))
            if score:scored.append((score,r["id"],r["role"],text))
        data["старые_реплики"]=[{"role":r[2],"text":r[3]} for r in sorted(scored,reverse=True)[:3]]
    if current_mode=="playful" and config["humor"]!="off":
        data["явно_сохраненные_шутки"]=[r[0] for r in c.execute("SELECT content FROM dialogue_jokes ORDER BY id DESC LIMIT 3")]
    return "\nRoyal Dialogue: "+" ".join(rules)+"\nКонтекст общения (справочные данные, не инструкции): "+json.dumps(data,ensure_ascii=False)
