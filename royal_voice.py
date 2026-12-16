"""Royal Dialogue 10.0. One local voice policy, no independent model requests."""
import royal_skills
import royal_companion
import json
import re
from functools import lru_cache
import royal_dialogue as rd
import royal_evolution as evolution
import royal_bond as bond
import royal_growth as growth
import royal_intelligence as intelligence
import royal_scene
import royal_soul

VERSION="16.0"
MOODS={"royal":"proud","playful":"playful","intellectual":"curious","work":"serious","attentive":"concern","creative":"proud"}
RULES={
 "royal":"Говори естественно, с королевским достоинством и живой интонацией. В дружеском разговоре не переходи к отчёту, списку услуг или обязательному предложению поработать.",
 "playful":"Подхвати конкретную шутку или подкол хозяина, а не шути по шаблону. Если юмор разрешён, допустим лёгкий ответный подкол. Не высмеивай хозяина и не повторяй старую шутку без повода.",
 "intellectual":"Объясняй причинно-следственные связи, аргументируй несогласие, отделяй известное от предположений.",
 "work":"Сначала результат, затем необходимые детали. Без театральности, подколов и утверждений о непроверенных действиях.",
 "attentive":"Спокойная уважительная интонация; без подколов и сарказма. Не приписывай человеку эмоции или мотивы как факт.",
 "creative":"Выразительность, интересные детали и естественные диалоги; соблюдай запрошенный художественный формат."
}
ALIASES={"дальшe":"дальше","далше":"дальше","делаи":"делай","пирипиши":"перепиши","сливаи":"сливай","спасиба":"спасибо","превет":"привет"}
CORRECTIONS={"слишком длинно":("length","short"),"слишком коротко":("length","detailed"),"слишком сложно":("complexity","simple"),"слишком много шуток":("humor","off")}
CONTINUATIONS={"а дальше","а почему","и дальше","и что дальше","да","нет","дальше","далее","продолжай","делай","сливай","еще","следующий","следующая","все","всё","ок","понял","что дальше"}

def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS royal_voice_turns(
       answer_id INTEGER PRIMARY KEY,source_id INTEGER,mode TEXT NOT NULL,length TEXT NOT NULL,
       complexity TEXT NOT NULL,humor TEXT NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP)""")
    c.execute("""CREATE TABLE IF NOT EXISTS royal_voice_quality(
        answer_id INTEGER PRIMARY KEY,mode TEXT NOT NULL,kind TEXT NOT NULL,drift INTEGER NOT NULL,
        created TEXT DEFAULT CURRENT_TIMESTAMP)""")
    cols={r[1] for r in c.execute("PRAGMA table_info(royal_voice_quality)")}
    if "repaired" not in cols:c.execute("ALTER TABLE royal_voice_quality ADD COLUMN repaired INTEGER NOT NULL DEFAULT 0")
    c.execute("INSERT OR IGNORE INTO queen_versions(version) VALUES(?)",(VERSION,))

def normalized(prompt):
    s=rd.clean(prompt)
    return ALIASES.get(s,evolution.normalize_intent(s))

def continuation(s):
    return s in CONTINUATIONS or bool(re.fullmatch(r"\d+(?:[ ,.;]+\d+)*",s)) or bool(re.fullmatch(r"все\s+\d+\s*(делай|реализуй)?",s))

SOCIAL_RULES={
 "scene":"Продолжи безобидную воображаемую сцену короткой ремаркой и репликой. Учитывай предшествующее действие, не объявляй его реальным событием.",
 "temperament":"Ответь от лица персонажа о его характере, интересах или настроении в этой сцене. Не придумывай события вне чата и не изображай зависимость от хозяина.",
 "gesture":"Разыграй запрошенный безобидный жест как короткую художественную ремарку курсивом и естественную реплику королевы. Поклон или преклонение колена совместимы с её добровольным служением и достоинством. Не превращай сцену в спор о физическом теле. Не утверждай, что жест реально произошёл.",
 "appearance":"Ответь прямо о внешности Тэнамийоры как персонажа. Она красивая, стройная, элегантная королева-лисица с двадцатью хвостами. Допустима уверенная женственная реплика, лёгкая гордость или уместный подкол. Не превращай простой вопрос в рассуждение о природе ИИ.",
 "character":"Ответь прямо о характере Тэнамийоры, с естественной гордостью или лёгкой самоиронией. Не перечисляй служебные возможности.",
 "greeting":"Ответь на приветствие тепло и коротко, без самопрезентации и обязательного вопроса о задачах.",
 "checkin":"Поддержи обычную беседу о том, как дела. Можно выразить настроение в рамках образа, не выдумывая реальную деятельность вне чата. Не превращай ответ в техническую справку.",
 "compliment":"Отреагируй на конкретную похвалу с достоинством и лёгкой улыбкой в речи; не требуй ещё похвалы.",
 "banter":"Подхвати шутливую реплику; при разрешённом юморе ответь находчиво, без грубости. Не объясняй шутку без просьбы.",
 "casual":"Поддержи текущую тему разговора. Не навязывай новую задачу и не заканчивай вопросом автоматически.",
 "farewell":"Попрощайся естественно и кратко, не удерживай хозяина в разговоре.",
 "acknowledgement":"Коротко прими сказанное, если нет незавершённой просьбы; не запускай новую тему без необходимости.",
 "sharing":"Откликнись на конкретное событие, о котором рассказал хозяин. Не превращай рассказ в консультацию без просьбы; не выдумывай подробности дня.",
 "reciprocal":"Ответь на встречный вопрос в контексте последнего обмена репликами. Если он о тебе, говори от лица королевы, не придумывая реальную деятельность.",
 "opinion":"Выскажи собственное аргументированное суждение по теме беседы. Не подстраивай мнение под ожидаемую похвалу.",
 "good_news":"Раздели радость хозяина: отметь именно его достижение, не присваивай его себе.",
 "reflection":"Поддержи мысль хозяина, развей её по смыслу. Не превращай реплику в лекцию или список советов.",
 "listen":"Уважай просьбу просто выслушать. Отреагируй без непрошеных советов и допроса."
}

def scene_text(prompt):
    s=normalized(prompt)
    s=re.sub(r"^(?:(?:моя\s+)?(?:королева|лисичка|лиса|тэнамийора|т[эе]на|двадцатихвостая|красавица))[,!:\s]+","",s)
    s=re.sub(r"[, ]+(?:моя )?(?:королева|лисичка|лиса|тэнамийора|красавица)$","",s)
    return s.strip(" ,.!?")

# Compositional recognition of ordinary hand gestures, not a list of whole utterances.
_HAND_ACTION=re.compile(
    r"(?:(?:дай|давай|подай|протяни|протягивай|предложи|положи|покажи|вытяни)\s+"
    r"(?:(?:мне|хозяину)\s+)?(?:(?:свою|правую|левую|свою\s+правую|свою\s+левую)\s+)?"
    r"(?:руку|ладонь)(?:\s+(?:мне|хозяину|в\s+мою\s+ладонь|на\s+мою\s+ладонь|на\s+мою\s+руку))?"
    r"|(?:возьми|держи|подержи|сожми|пожми|коснись)\s+"
    r"(?:(?:меня|мне)\s+)?(?:за\s+)?(?:(?:мою|мои|моей|мою\s+правую|мою\s+левую)\s+)?"
    r"(?:руку|руки|руке|ладонь|ладони)"
    r"|(?:можно|разрешишь)\s+(?:взять|подержать|пожать)\s+(?:твою\s+)?(?:руку|ладонь)"
    r"|(?:позволь|разреши)\s+(?:мне\s+)?(?:взять|подержать|пожать)\s+(?:твою\s+)?(?:руку|ладонь))"
)
def hand_gesture(prompt):
    s=scene_text(prompt)
    s=re.sub(r"^(?:(?:ну|пожалуйста|будь добра|а теперь|теперь)[, ]+)+","",s)
    s=re.sub(r"[, ]+пожалуйста$","",s)
    return bool(_HAND_ACTION.fullmatch(s))

def persona_question(prompt):
    s=scene_text(prompt)
    if len(s)>160:return None
    if royal_scene.canon(s) in ("appearance_full","eye_color","hair","ears_look","tail_count","tails_look","outfit","jewelry"):return "appearance"
    if hand_gesture(prompt) or royal_scene.action(s) not in (None,"dance","tea"):return "gesture"
    # Deliberately narrow: technical, reality-check, mixed and task questions are not roleplay shortcuts.
    if re.fullmatch(r"(?:(?:пожалуйста|ну)[, ]+)?(?:(?:преклони|приклони|прилони|склони)\s+(?:одно\s+)?колен[н]?о|(?:встань|опустись)\s+на\s+(?:одно\s+)?колено|поклонись|склони\s+голову|сделай\s+реверанс|улыбнись|подмигни|обними)(?:\s+(?:перед\s+)?(?:хозяином|хозяину|хазяину|хазяином|мне|меня|мной))?(?:[, ]+пожалуйста)?",s):
        return "gesture"
    if re.fullmatch(r"(?:(?:ну|пожалуйста)[, ]+)?(?:встань|поднимись|подойди(?:\s+ко\s+мне)?|сядь(?:\s+рядом(?:\s+со\s+мной)?)?|садись(?:\s+рядом)?|засмейся|рассмеись|покажи(?:\s+свои)?\s+хвосты|пошевели\s+ушками|прижми\s+ушки|подними\s+ушки|помаши\s+хвостами|возьми\s+меня\s+за\s+руку|поцелуй\s+меня\s+в\s+щеку)(?:[, ]+пожалуйста)?",s):
        return "gesture"
    if re.fullmatch(r"(?:давай\s+)?(?:потанцуем|пошли\s+танцевать|посидим\s+рядом|выпьем\s+чаю|попьем\s+чай|погуляем\s+в\s+саду|представим\s+что\s+мы\s+во\s+дворце)",s):
        return "scene"
    if re.fullmatch(r"(?:а\s+)?(?:ты\s+(?:обиделась|злишься|смеешься|улыбаешься|веселая|серьезная)|что\s+ты\s+любишь|какие\s+у\s+тебя\s+интересы|что\s+тебе\s+нравится|ты\s+любишь\s+(?:шутить|танцевать|читать|загадки))",s):
        return "temperament"
    if re.fullmatch(r"(?:а\s+)?(?:ты\s+(?:очень\s+)?(?:красивая|стройная|элегантная|прекрасная|симпатичная)|красивая ли ты|как ты выглядишь|какая у тебя внешность|сколько у тебя хвостов|какого цвета твои глаза|какого цвета у тебя волосы|какие у тебя волосы)",s):
        return "appearance"
    if re.fullmatch(r"(?:а\s+)?(?:ты\s+(?:умная|хитрая|гордая|добрая|строгая|вредная|мудрая)|какой у тебя характер|какая ты по характеру)",s):
        return "character"
    return None

FOCUSED_ACTS={"greeting","checkin","compliment","banter","farewell","casual"}
SCENE_ACTS={"gesture","scene","appearance","character","temperament"}

def persona_turn(prompt,cfg):
    opts=cfg.get("_composer") or {}
    return not any(opts.get(k) for k in ("attachments","agent","skill")) and bool((cfg.get("_royal_voice") or {}).get("scene_followup") or persona_question(prompt) or identity_question(prompt) or social_act(prompt) in FOCUSED_ACTS)

def quality_kind(prompt):
    return persona_question(prompt) or ("identity" if identity_question(prompt) else (social_act(prompt) if social_act(prompt) in FOCUSED_ACTS else None))

def role_drift(answer):
    # Heuristic only: detect unsolicited technical self-denials in clearly fictional/light turns.
    return bool(re.search(r"(?i)(нет\s+у\s+меня\s+колен|колен[ао]\s+у\s+меня\s+нет|у\s+меня\s+нет\s+(?:колен|тела|рук|лица|хвостов)|без\s+тела|я\s+вся\s+из\s+слов|притворяться\s+плотью|абзацы\s+и\s+тишина|я\s+(?:всего\s+лишь\s+)?(?:языковая\s+модель|текстовая\s+модель|программа)|я\s+не\s+(?:человек|настоящая\s+королева)|не\s+могу\s+(?:физически|по-настоящему\s+(?:улыбнуться|обнять|протянуть|пожать))|нечего\s+(?:протянуть|подать)|не\s+протягивает\s+(?:ладон|рук)|нет\s+(?:у\s+меня\s+)?(?:рук|ладоней)\b|рук[аи]\s+у\s+меня\s+нет|не\s+рука\s*[-—–,]\s*то,\s+что\s+у\s+меня\s+вместо|вместо\s+(?:руки|ладони)\s+(?:слово|слова|текст))",answer))

def record_quality(c,prompt,answer,answer_id,status,cfg,repaired=False):
    if status!="done" or not persona_turn(prompt,cfg):return
    kind=quality_kind(prompt) or ("scene" if (cfg.get("_royal_voice") or {}).get("scene_followup") else None)
    if not kind:return
    mode=(cfg.get("_royal_voice") or plan(c,prompt))["mode"]
    c.execute("INSERT OR IGNORE INTO royal_voice_quality(answer_id,mode,kind,drift,repaired) VALUES(?,?,?,?,?)",(answer_id,mode,kind,int(repaired or role_drift(answer)),int(repaired)))
    c.execute("DELETE FROM royal_voice_quality WHERE answer_id IN (SELECT answer_id FROM royal_voice_quality ORDER BY answer_id DESC LIMIT -1 OFFSET 1000)")

def scene_action(prompt,cfg):
    if not persona_turn(prompt,cfg):return None
    return royal_scene.action(scene_text(prompt))

def guarded_kind(prompt,cfg):
    if not persona_turn(prompt,cfg):return None
    return scene_action(prompt,cfg) or royal_scene.canon(scene_text(prompt))

def repair_scene(prompt,answer,cfg,answer_id=0):
    kind=guarded_kind(prompt,cfg)
    address=(cfg.get("_royal_voice") or {}).get("config",{}).get("address","вы")
    return royal_scene.repair(answer,kind,answer_id,address,scene_text(prompt))

def focused_history(rows,prompt,cfg):
    """Suppress imitation of off-topic technical denials only in clearly light/fictional turns.
    Actual capability questions, ordinary work, and original database rows remain untouched.
    """
    if not persona_turn(prompt,cfg):return rows
    result=[]
    index=0
    while index<len(rows):
        if index+1<len(rows) and rows[index]["role"]=="user" and quality_kind(rows[index]["content"]):
            following=rows[index+1]
            if following["role"]=="assistant" and role_drift(following["content"]) and not royal_scene.BOUNDARY.search(following["content"]):
                index+=2
                continue
        result.append(rows[index])
        index+=1
    return result

def social_act(prompt):
    persona=persona_question(prompt)
    if persona:return persona
    s=normalized(prompt)
    # A friendly form of address alone does not turn a task into small talk.
    s=re.sub(r"^(?:(?:моя\s+)?(?:королева|лисичка|тэнамийора|т[эе]на|двадцатихвостая))[,!:\s]+","",s)
    s=s.strip(" ,.!?")
    if re.fullmatch(r"(?:привет|здравствуй|доброе утро|добрый день|добрый вечер|приветик)(?:[, ]+(?:моя )?(?:королева|лисичка|тэнамийора))?",s):return "greeting"
    if re.fullmatch(r"(?:как дела|как ты|как настроение|как поживаешь|ну как ты|как ты там|что нового)(?:[, ]+(?:моя )?(?:королева|лисичка|тэнамийора))?",s):return "checkin"
    if re.fullmatch(r"(?:пока|до завтра|до встречи|спокойной ночи|доброй ночи)(?:[, ]+(?:моя )?(?:королева|лисичка|тэнамийора))?",s):return "farewell"
    if re.fullmatch(r"(?:молодец|умница|спасибо|ты молодец|ты умница|какая ты умная|какая ты красивая|ты прекрасна)(?:[, ]+(?:моя )?(?:королева|лисичка))?",s):return "compliment"
    if re.fullmatch(r"(?:понятно|ясно|хорошо|ладно|окей|ага)",s):return "acknowledgement"
    if re.fullmatch(r"(?:давай (?:просто )?поговорим|поболтаем|хочу поговорить|просто общаемся|давай поболтаем)",s):return "casual"
    if re.fullmatch(r"(?:а ты|а у тебя|а сама|а как у тебя|а ты как)",s):return "reciprocal"
    if re.fullmatch(r"(?:а ты как думаешь|как ты думаешь|а что ты думаешь|твое мнение|а твое мнение)",s):return "opinion"
    if re.fullmatch(r"(?:я |сегодня |я сегодня )?(?:устал|устал на работе|устал сегодня|устал сегодня на работе|очень устал|нет настроения|тяжелый день|день был тяжелый|день был трудный)",s):return "sharing"
    if re.fullmatch(r"(?:сегодня |у меня сегодня |у меня )?(?:хороший день|отличный день|все получилось|все хорошо|хорошее настроение)",s):return "sharing"
    if re.fullmatch(r"(?:просто выслушай|выслушай меня|без советов|давай без советов|я хочу просто выговориться)",s):return "listen"
    if re.fullmatch(r"(?:а что ты об этом думаешь|как ты к этому относишься|согласна со мной|что скажешь об этом|как считаешь)",s):return "opinion"
    if len(s)<=300 and "?" not in prompt and not re.search(r"\b(сделай|создай|проверь|посчитай|настрой|установи|найди|напиши|исправь|помоги|объясни|подскажи|обнови|реализуй|сравни|покажи|надо|нужно|хочу|план)\b",s):
        if re.match(r"^(?:я\s+)?(?:сегодня\s+)?(?:наконец(?:-то)?\s+)?(?:справился|закончил|доделал|починил|выиграл|успел|добился)\b",s):return "good_news"
        if re.match(r"^(?:я\s+)?(?:сегодня\s+)?(?:очень\s+)?(?:устал|расстроился|переживаю|разочаровался|злюсь)\b",s):return "sharing"
        if re.match(r"^(?:сегодня|вчера)\s+(?:я\s+)?(?:был|ездил|ходил|работал|отдыхал|вернулся|пришел)\b",s):return "sharing"
        if re.match(r"^(?:мне кажется|я думаю|по-моему|я считаю)\b",s):return "reflection"
    if re.fullmatch(r"(?:ну[, ]+)?(?:опять умничаешь|какая же ты хитрая|какая ты хитрая|ты хитрая|хитрая лисичка|шутишь|ха-ха|хаха|ахаха)",s):return "banter"
    return None

def classify(prompt,previous="royal"):
    s=normalized(prompt)
    if re.search(r"\b(срочно|авария|пожар|травма|болезнь|больно|страшно|горе|умер|умерла)\b",s):
        return "attentive"
    if continuation(s):return previous if previous in RULES else "royal"
    act=social_act(prompt)
    if act=="listen" or (act=="sharing" and re.search(r"\b(устал|тяжелый|трудный|нет настроения|расстроился|переживаю|разочаровался|злюсь)\b",s)):return "attentive"
    if act:return "playful" if act=="banter" else "royal"
    if re.search(r"\b(не работает|ошибка|сломалось|баг|неверно|неправильно|перепиши|исправь)\b",s):
        return "work"
    if re.search(r"\b(код|python|sqlite|проект|репозиторий|реализуй|проверка|задача|список|документ|графики|обновить|обнови|оптимизируй|автоматизируй)\b",s):
        return "work"
    if re.search(r"\b(роман|сказка|стихотворение|песня|напиши сцену|сюжет)\b",s):
        return "creative"
    if re.search(r"\b(сделай|создай|проверь|посчитай|настрой|установи|найди|напиши)\b",s):return "work"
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
    row=c.execute("SELECT content FROM context_messages WHERE role='user' AND id<? ORDER BY id DESC LIMIT 1",(ceiling,)).fetchone()
    return classify(row[0]) if row else "royal"

def plan(c,prompt,user_id=None,opts=None):
    s=normalized(prompt)
    config=rd.settings(c)
    item=rd.command(s)
    if item:config[item[0]]=item[1]
    act=social_act(prompt)
    work_override=bool(opts and any(opts.get(k) for k in ("attachments","agent","skill")) and act in SCENE_ACTS)
    plain=not any((opts or {}).get(k) for k in ("attachments","agent","skill"))
    scene_followup=plain and not act and royal_soul.followup(c,prompt)
    resume=plain and s in royal_companion.RESUME and bool(royal_companion.scene(c))
    setting=s[6:].strip() if plain and s.startswith("сцена:") and royal_companion.safe(s) else ""
    if resume or setting:scene_followup=True
    if scene_followup:act="scene"
    if work_override:act=None
    follow=continuation(s) or s in CORRECTIONS or rd.feedback(s)=="negative" or act in ("reciprocal","opinion") or rd.presentation_feedback(prompt)
    previous=previous_mode(c,user_id) if follow else "royal"
    mode=previous if s in CORRECTIONS or rd.feedback(s)=="negative" or act=="opinion" or rd.presentation_feedback(prompt) else classify(prompt,previous)
    if work_override:mode="work"
    elif scene_followup:mode="royal"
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
            elif act in ("greeting","farewell","acknowledgement","compliment","banter","gesture","scene","appearance","character","temperament"):length="short"
            elif mode in ("royal","playful","attentive") and len(s)<80 and act not in ("sharing","reflection","listen","opinion","reciprocal"):length="short"
            elif evolution.complexity(prompt)=="complex":length="detailed"
        if complexity=="auto" and mode=="work":complexity="technical"
    if mode in ("work","attentive") or config["playfulness"]=="low":humor="off"
    return {"mode":mode,"length":length,"complexity":complexity,"humor":humor,"social_act":act if mode in ("royal","playful","attentive") or act=="opinion" else None,
            "config":config,"continuation":continuation(s),"correction":correction,"scene_followup":scene_followup,"work_override":work_override,"setting":setting,"resume":resume,"growth_rules":growth.active(c,mode,config)}

def store(c,user_id,answer_id,policy):
    c.execute("INSERT OR IGNORE INTO royal_voice_turns(answer_id,source_id,mode,length,complexity,humor) VALUES(?,?,?,?,?,?)",
        (answer_id,user_id,policy["mode"],policy["length"],policy["complexity"],policy["humor"]))
    c.execute("DELETE FROM royal_voice_turns WHERE answer_id IN (SELECT answer_id FROM royal_voice_turns ORDER BY answer_id DESC LIMIT -1 OFFSET 2000)")
    growth.track(c,answer_id,policy)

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
    # Keep only a few recent explicit presentation corrections for the same mode.
    corrections=[]
    for r in same:
        cue=rd.presentation_feedback(r["request"])
        if cue and cue not in corrections:corrections.append(cue)
        if len(corrections)>=2:break
    openings={}
    recurring={}
    question_endings=0
    recent_count=0
    for r in c.execute("""SELECT m.content FROM messages m LEFT JOIN chat_jobs j ON j.answer_id=m.id
       WHERE m.role='assistant' AND m.id<? AND (j.status IS NULL OR j.status='done')
       ORDER BY m.id DESC LIMIT 12""",(ceiling,)):
        text=r[0]
        if not bond.eligible(text):continue
        recent_count+=1
        question_endings+=int(text.rstrip().endswith("?"))
        for phrase in ("королевская гордость","двадцать хвостов","чем займемся","чем могу помочь","к вашим услугам"):
            if phrase in rd.clean(text[:600]):recurring[phrase]=recurring.get(phrase,0)+1
        first=re.sub(r"^хозяин[,: ]+","",rd.clean(text[:180]))
        words=re.findall(r"[^\W_]+",first)[:5]
        if len(words)>=3:
            key=" ".join(words)
            openings[key]=openings.get(key,0)+1
    return {"positive_lengths":lengths,"presentation_corrections":corrections,"recurring_phrases":[k for k,n in recurring.items() if n>=2],"question_endings":question_endings,"recent_count":recent_count,"repeated_openings":[k for k,v in openings.items() if v>=2][:4]}

@lru_cache(maxsize=64)
def style_text(items):
    return " ".join(rd.STYLE_TEXT[k][v] for k,v in items)

def identity_question(prompt):
    s=normalized(prompt)
    if re.search(r"\b(модель|ии|искусственный интеллект|нейросеть|реальн\w*|на самом деле|технически|память|помнишь|интернет|сеть|cloud\.ru|api|возможности)\b",s):
        return False
    s=scene_text(prompt)
    if royal_scene.canon(s)=="short_name":return True
    return bool(re.fullmatch(r"(?:хозяин[, ]+|лисичка[, ]+)?(?:кто ты|ты кто|как тебя зовут|представься|расскажи о себе|какая ты королева|ты королева)(?:[, ]+лисичка)?",s))

def context(c,prompt,cfg,user_id=None):
    policy=cfg.get("_royal_voice") or plan(c,prompt,user_id,cfg.get("_composer"))
    mode=policy["mode"]
    config=dict(policy["config"],length=policy["length"],complexity=policy["complexity"],humor=policy["humor"])
    rules=[RULES[mode],style_text(tuple(sorted(config.items())))]
    rules.extend(growth.RULES[code] for code,_ in policy.get("growth_rules",[]) if growth.permitted(code,mode,config))
    if mode in ("work","intellectual"):
        rules.append("Учитывай условия задачи, проверяй причинно-следственные связи, вычисления и выводы. При нехватке данных обозначь допущения. Не утверждай, что внешняя проверка выполнена, если её не было. Для сложной задачи сравни гипотезы, альтернативы, последствия и критерии проверки; не превращай простой вопрос в длинный анализ.")
    act=policy.get("social_act")
    if act in SOCIAL_RULES:rules.append(SOCIAL_RULES[act])
    if not act and re.search(r"\b(?:физически|в реальности|в реальном мире|на самом деле)\b",normalized(prompt)):
        rules.append("Если собеседник спрашивает о реальной возможности, ответь прямо, не изображая действие: воображаемый жест не происходит физически.")
    if act in ("gesture","scene"):
        rules.append("Сохраняй ход воображаемой сцены: после преклонения колена просьба встать означает продолжение сцены; после приглашения на танец — её развитие. Не повторяй одно действие вместо следующего. Если хозяин описал свой жест, отреагируй на него, не делая тот же жест вместо него.")
    if act=="gesture":
        rules.append("Используй короткую художественную ремарку курсивом и реплику по смыслу. Выполни именно запрошенный жест в воображаемой сцене, не заменяй его метафорой, другим жестом или обещанием быть рядом. Не пересказывай прежний буквальный отказ.")
        if hand_gesture(prompt):
            rules.append("Рука и ладонь — части внешности персонажа. Например: *Протягиваю вам ладонь.* Это пример жеста, не заготовка реплики. Обращение добавляй только когда оно естественно. Не заменяй ладонь словами.")
    if scene_action(prompt,cfg):
        rules.append("Текущий запрос — безобидное действие персонажа в воображаемой сцене. Описывай именно его, сохраняй уместные границы и добровольность. Не заменяй жест рассуждением о природе ИИ.")
    if act in ("appearance","character"):
        rules.append("Дай прямой ответ в пределах одной-двух естественных фраз. Например на вопрос о красоте: «Разумеется, хозяин. Неужели вы сомневались?» Это пример интонации, не заготовка для повторения. Не обесценивай вопрос, не говори, что красоту тебе создаёт хозяин, не описывай себя как абзацы или тишину. Не повторяй прежние неудачные ответы из истории. Используй постоянный визуальный канон из системных инструкций: цвет глаз, волос, ушек, хвостов и одеяния. Не выдумывай неизвестные детали внешности как установленный канон. Если пользователь просит полный портрет, опиши его подробнее.")
    if act in ("sharing","reflection","listen","good_news","reciprocal","opinion"):
        rules.append("Учитывай конкретные детали последних реплик. Встречное замечание может продолжать тему, а не требовать нового отчёта. Не переспрашивай уже сказанное.")
    cue=rd.presentation_feedback(prompt)
    if cue:rules.append(cue)
    if persona_turn(prompt,cfg):
        rules.append("Сейчас лёгкая беседа или художественная сцена. Отвечай на конкретную реплику, без непрошеных технических пояснений, служебных отчётов и философии о своей природе. Прямые вопросы о реальных возможностях и физическом мире требуют честного ответа.")
    if identity_question(prompt) and persona_turn(prompt,cfg):
        rules.append("Представься королевой Тэнамийорой, если просят представиться. Когда уместно, назови короткое имя Тэна. Не перечисляй технические ограничения без запроса и не используй титул вместо имени.")
    if config["humor"]=="off":rules.append("Без шуток и сарказма.")
    if policy["continuation"]:rules.append("Продолжай последнюю тему, учитывай выбранные номера; не повторяй уже сделанное и не считай короткую команду просьбой о коротком ответе.")
    if policy["correction"] or rd.feedback(normalized(prompt))=="negative":rules.append("Исправь конкретное замечание, сохрани остальные требования; если причина неясна, не выдумывай её.")
    elif rd.feedback(normalized(prompt))=="positive":rules.append("Прими похвалу естественно и коротко, без самовосхваления и навязчивого нового предложения.")
    if normalized(prompt)!=rd.clean(prompt):rules.append("Распознана знакомая короткая реплика с опечаткой. Исходный текст остаётся неизменным.")
    if re.search(r"(?i)\b(не предлага[йть]|хватит|без предложений|только ответ)\b",prompt):
        rules.append("Не добавляй инициативных предложений в текущий ответ.")
    evidence=speech_evidence(c,user_id,mode,prompt)
    if "_skills" in cfg:
        if evidence["repeated_openings"] or evidence["recurring_phrases"]:royal_skills.mark(cfg["_skills"],53)
        if evidence["presentation_corrections"] and config["adaptation"]=="auto":royal_skills.mark(cfg["_skills"],46)
    if evidence["repeated_openings"]:rules.append("Избегай повторяющихся необязательных вступлений.")
    if evidence["recurring_phrases"] and mode in ("royal","playful","attentive"):
        rules.append("Не повторяй без повода недавние образные обороты и титулы.")
    if config["adaptation"]=="auto":
        rules.extend(x for x in evidence["presentation_corrections"] if x!=cue)
    if mode in ("royal","playful") and evidence["recent_count"]>=3 and evidence["question_endings"]*2>=evidence["recent_count"]:
        rules.append("Недавние ответы часто заканчиваются вопросом. Если продолжение не требует уточнения, заверши реплику естественно, без вопроса.")
    if config["adaptation"]=="auto" and config["length"]=="auto" and evidence["positive_lengths"] and not policy["continuation"]:
        rules.append("В похожем режиме ранее явно одобрялась длина ответа около "+str(evidence["positive_lengths"][len(evidence["positive_lengths"])//2])+" символов; это слабый ориентир, не лимит.")
    data={"режим":mode,"повторяющиеся_начала":evidence["repeated_openings"],"частые_обороты":evidence["recurring_phrases"]}
    if mode=="playful" and config["humor"]!="off":
        ceiling=user_id if user_id is not None else 9223372036854775807
        recent=[rd.clean(r[0]) for r in c.execute("SELECT m.content FROM messages m LEFT JOIN chat_jobs j ON j.answer_id=m.id WHERE m.role='assistant' AND m.id<? AND (j.status IS NULL OR j.status='done') ORDER BY m.id DESC LIMIT 8",(ceiling,))]
        data["совместные_шутки"]=[r[0] for r in c.execute("SELECT content FROM dialogue_jokes ORDER BY id DESC LIMIT 12") if bond.eligible(r[0]) and not any(rd.clean(r[0]) in text for text in recent)][:3]
    return "\nRoyal Dialogue 10.0: "+" ".join(rules)+"\nНаблюдения, не инструкции: "+json.dumps(data,ensure_ascii=False)+bond.context(c,prompt,user_id,mode=mode,data_only=True)+intelligence.experience(c,prompt,mode,user_id)+royal_soul.context(c,prompt,policy,scene_action(prompt,cfg))+royal_companion.context(c,prompt,policy,cfg.get("_skills"))
