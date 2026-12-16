"""Observable local actions and bounded response guidance. No model calls."""
import json
import re
import time
import royal_dialogue as rd
import royal_evolution as evolution
import royal_growth as growth

# Stable numbers match the skill list. A cue is a suggestion, never a claim of success.
GROUPS = (
    (1, "mind", "Понимание намерения|Контекст|Ассоциации|Критический разбор|Самопроверка|Стратегия|Варианты|Причины|Подтекст|Гибкость|Неопределённость|Своё мнение|Независимость|Планирование|Сверка результата"),
    (16, "heart", "Тон сообщения|Эмпатия|Эмоциональная память|Такт|Поддержка|Юмор|Игривость|Теплота|Достоинство|Терпение|Устойчивость|Ирония|Чувство момента|Примирение|Границы"),
    (31, "memory", "Эпизоды|Знания|Предпочтения|Обещания|Проекты|История общения|Время событий|Поиск связей|Объединение записей|Противоречия|Срок хранения|Приоритет памяти|Возврат к теме|Источники|Факты и вымысел|Исправления|Хронология|Отложенные дела"),
    (49, "voice", "Образ Королевы|Королевская речь|Словарь|Естественность|Повторы|Лисья хитрость|Любознательность|Самостоятельность|Эстетика|Интересы|Смена тона|Выразительность|Движения|Язык хвостов|Мимика|Непрерывность образа"),
    (65, "growth", "Самоанализ|Разбор ошибок|Учёт замечаний|Удачный приём|Опыт навыков|Привычки|Сравнение подходов|Контроль качества|Возврат к основе|Адаптация к модели|Разнообразие речи|Полезность|Цель развития|Дневник|Проверка правил|Ядро личности"),
    (81, "initiative", "Начало беседы|Возврат к теме|Идеи|Следующий шаг|Уточнение|Напоминание|Частота инициативы|Тишина|Предложение помощи|Продолжение проекта"),
)
CATALOG = {start+i:(group,name) for start,group,names in GROUPS for i,name in enumerate(names.split("|"))}

# Match words only in the user's own turn, never in attachments or retrieved notes.
GUIDES = {
 3: ("аналог|ассоциац|с чем связан|похож", "Подбери знакомую аналогию и обозначь границу сходства."),
 4: ("проверь|оцени|критик|правда ли|верно ли", "Проверь предпосылки, найди контрпример и отдели факт от предположения."),
 5: ("перепровер|проверь|рассчита|посчитай|реши", "Сверь вывод с исходными данными, для вычисления используй обратную проверку."),
 6: ("стратег|долгосроч|на год|последств", "Рассмотри ближайший и долгосрочный эффект, укажи риск и точку пересмотра."),
 7: ("вариант|сравни|выбрать|альтернатив", "Сопоставь варианты по одним критериям и объясни компромисс."),
 8: ("почему|причин|из-за чего|ошибк|сбой", "Раздели наблюдение, возможные причины и проверку, которая их различит."),
 9: ("намек|подтекст|что имел|между строк", "Предложи вероятное прочтение и нейтральную альтернативу без приписывания мотивов."),
 10: ("передумал|по-другому|иначе|измени подход|новые данные", "Учти новое ограничение, пересмотри прежнее решение и сохрани остальные условия."),
 11: ("насколько|уверена|вероятно|точно ли|прогноз", "Укажи что известно, чего не хватает для уверенного вывода и как проверить."),
 12: ("твое мнение|что думаешь|как считаешь|что выберешь", "Дай свой выбор и самую вескую причину, по которой его можно пересмотреть."),
 13: ("согласна|я прав|подтверди|так ведь", "Оцени тезис независимо. Исправь ошибку прямо и уважительно, если она есть."),
 14: ("план|этап|пошагово|реализуй|разбей", "Раздели задачу на зависимые этапы с проверяемым результатом."),
 15: ("все пункты|все ли|готово ли|по списку|реализуй", "Сверь результат с каждым условием, перечисли пропуски без ложных заявлений о выполнении."),
 17: ("устал|груст|тяжело|одиноко|пережива|страшно|радост|я рад", "Отзовись на конкретную переживаемую ситуацию. Не ставь диагноз."),
 19: ("неловко|стыдно|деликатно|обид", "Говори бережно, без оценок личности и непрошеных советов."),
 20: ("поддержи|выслушай|мне плохо|мне тяжело|я устал", "Сначала выслушай. Если просят о помощи, предложи одно посильное действие."),
 21: ("пошути|шутк|рассмеши|юмор", "Используй одну уместную шутку о ситуации, избегай насмешек над человеком."),
 22: ("подколи|поиграем|игрив|хаха|ахаха", "Ответь игриво и легко, без навязчивого продолжения."),
 23: ("нежн|теплые слова|обними|ласков", "Передай тепло без давления, требований близости или взаимности."),
 24: ("достоинств|гордост|ты королева", "Сохрани уверенную, спокойную речь Королевы без высокомерия."),
 25: ("еще раз|не понял|повтори|объясни проще", "Объясни терпеливо другим способом и приведи простой пример."),
 27: ("сарказм|ирони|ну конечно|ага, как же", "Учти возможность иронии. Не считай её буквальным согласием."),
 29: ("поссорил|конфликт|помирить|помириться|разноглас", "Назови интересы сторон без домыслов и предложи нейтральную реплику для примирения."),
 30: ("не спрашивай|без советов|не мешай|не предлагай|оставь меня|помолчи", "Уважай обозначенную границу. Не задавай встречных вопросов и не продолжай тему."),
 51: ("называй|обращайся|как ты говоришь|твой словарь", "Учитывай известные обращения и выражения. Не выдумывай общую историю."),
 52: ("естествен|по-человечески|без шаблон|привет", "Ответь живой репликой без канцеляризмов и перечня возможностей."),
 54: ("хитрая|лисья хитрость|лисичка", "Добавь лёгкую лисью находчивость, не вводи собеседника в заблуждение."),
 55: ("тебе интересно|что тебе любопытно|любознатель", "Выбери один любопытный аспект темы и объясни интерес к нему."),
 56: ("реши сама|на твой вкус|выбери сама|как лучше", "Сделай обоснованный выбор по условиям задачи, не перекладывай его на собеседника."),
 57: ("красив|дизайн|оформлен|эстетик|палитр", "Обоснуй эстетический выбор композицией, контрастом и удобством."),
 58: ("чем увлекаешься|что ты любишь|твои интересы", "Расскажи о вкусе персонажа в рамках её образа, не приписывай себе реальных событий."),
 60: ("поклонись|сцен[ау]|улыбнись|жест", "Передай действие одной выразительной ремаркой в рамках вымысла."),
 62: ("хвост", "Если просят действие, передай оттенок настроения одним движением хвостов. На вопрос о числе ответь прямо."),
 63: ("взгляд|подмигни|улыбнись|мимик", "В художественной сцене согласуй взгляд и выражение лица с репликой."),
 65: ("оцени свой|самоанализ|что улучшить в ответе", "Оцени предыдущий ответ по точности и полезности, предложи конкретное улучшение."),
 66: ("не так|не работает|неправильно|ошиблась|ошибся", "Отдели свою ошибку от возможной внешней причины и предложи проверяемое исправление."),
 75: ("перефразируй|другими словами|разнообраз", "Замени повторяющиеся обороты, сохрани точные термины и имена."),
 83: ("предложи идеи|придумай|новые идеи|что добавить", "Предложи разные идеи, укажи ценность каждой и один недорогой эксперимент."),
 84: ("что дальше|следующий шаг|что понадобится", "По текущей цели предложи следующий шаг и одно необходимое условие."),
 85: ("уточни|спроси меня|задай вопрос", "Уточни один недостающий параметр, который сильнее всего влияет на решение."),
 89: ("застрял|не получается|не знаю как|не справляюсь", "Предложи конкретную помощь с первым препятствием, без давления."),
 90: ("продолжим проект|продолжи проект|вернемся к проекту", "Напомни последнюю подтверждённую точку проекта и предложи следующий этап."),
}
PATTERNS={k:re.compile(r"\b(?:"+pattern+")") for k,(pattern,_) in GUIDES.items()}


def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS skill_trace(
      answer_id INTEGER PRIMARY KEY, phase TEXT NOT NULL, actions TEXT NOT NULL, cues TEXT NOT NULL,
      model TEXT NOT NULL, mode TEXT NOT NULL, applied TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS skill_debut(rule TEXT PRIMARY KEY,answer_id INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS skill_debut_answer ON skill_debut(answer_id);
    CREATE TABLE IF NOT EXISTS skill_checks(answer_id INTEGER PRIMARY KEY, checks TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS skill_reminders(
      id INTEGER PRIMARY KEY AUTOINCREMENT, due INTEGER NOT NULL, label TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS skill_preferences(id INTEGER PRIMARY KEY CHECK(id=1),ttl INTEGER DEFAULT 0,quiet_until INTEGER DEFAULT 0);
    INSERT OR IGNORE INTO skill_preferences(id) VALUES(1);
    """)


def choose(prompt,policy):
    s=evolution.normalize_intent(prompt)
    mode=policy["mode"]
    blocked=set()
    if mode in ("work","intellectual","attentive") or policy["humor"]=="off" or "без шуток" in s:
        blocked.update((21,22,54))
    if mode in ("work","intellectual") or policy.get("work_override"):
        blocked.update((23,24,60,62,63))
    if mode=="attentive" or policy["config"].get("warmth")=="reserved":
        blocked.add(23)
    hits=[k for k,p in PATTERNS.items() if k not in blocked and p.search(s[:2000])]
    if re.search(r"\b(?:не шути|без юмора|без иронии|не подкалывай)\b",s):
        hits=[k for k in hits if k not in (21,22,27,54)]
    if 30 in hits:
        hits=[30]+[k for k in hits if k not in (30,21,22,54,83,84,85,89,90)]
    if evolution.complexity(prompt)=="complex" and mode in ("work","intellectual"):
        hits.extend([14,15,5])
    return list(dict.fromkeys(hits))[:5]


def init_trace(cfg):
    return cfg.setdefault("_skills",{"actions":[],"cues":[],"applied":[]})


def mark(trace,*ids):
    for k in ids:
        if k not in trace["actions"]:trace["actions"].append(k)


def save(c,aid,cfg,phase):
    t=init_trace(cfg)
    policy=cfg.get("_royal_voice",{})
    c.execute("""INSERT OR REPLACE INTO skill_trace(answer_id,phase,actions,cues,model,mode,applied)
      VALUES(?,?,?,?,?,?,?)""",(aid,phase,json.dumps(t["actions"]),json.dumps(t["cues"]),
      str(cfg.get("model",""))[:240],policy.get("mode",""),json.dumps(t["applied"])))
    for rule in t["applied"]:
        c.execute("INSERT OR IGNORE INTO skill_debut(rule,answer_id) VALUES(?,?)",(rule,aid))
    c.execute("UPDATE ui_revision SET revision=revision+1 WHERE id=1")
    c.execute("INSERT OR REPLACE INTO message_revision VALUES(?,(SELECT revision FROM ui_revision WHERE id=1))",(aid,))
    c.execute("DELETE FROM skill_trace WHERE answer_id IN (SELECT answer_id FROM skill_trace ORDER BY answer_id DESC LIMIT -1 OFFSET 1000)")


def enrich(c,rows):
    ids=[r["id"] for r in rows if r["role"]=="assistant"]
    if not ids:return rows
    records={r["answer_id"]:r for r in c.execute("SELECT t.*,q.checks,EXISTS(SELECT 1 FROM skill_debut d WHERE d.answer_id=t.answer_id) debut FROM skill_trace t LEFT JOIN skill_checks q ON q.answer_id=t.answer_id WHERE t.answer_id IN ("+",".join("?" for _ in ids)+")",ids)}
    for row in rows:
        rec=records.get(row["id"])
        if not rec:continue
        row["skills"]={"phase":rec["phase"] if row.get("status")=="running" else row.get("status") or "done",
                       "debut":bool(rec["debut"]),"checks":json.loads(rec["checks"] or "[]"),"actions":json.loads(rec["actions"]),"cues":json.loads(rec["cues"]),"applied":json.loads(rec["applied"])}
    return rows


def catalog():
    return {i:{"group":g,"title":name,"hint":GUIDES[i][1] if i in GUIDES else LOCAL[i]} for i,(g,name) in CATALOG.items()}


def examples(c,model,mode):
    # Require explicit feedback on a completed response to the same model and mode.
    rows=c.execute("""SELECT f.kind,length(m.content) chars,t.answer_id,src.content
        FROM skill_trace t JOIN context_messages m ON m.id=t.answer_id
        JOIN royal_feedback f ON f.target_id=t.answer_id JOIN context_messages src ON src.id=f.source_id
        WHERE t.model=? AND t.mode=? AND f.kind IN ('positive','negative')
        AND t.created>=datetime('now','-30 days')
        ORDER BY t.answer_id DESC LIMIT 40""",(model,mode)).fetchall()
    return [r for r in rows if rd.clean(r["content"]) in ("хороший ответ","так лучше","вот так хорошо","не понравилось","слишком длинно","слишком коротко","плохо","не то")][:20]


def learned(c,cfg,p,t):
    if not growth.enabled(c) or p["config"]["adaptation"]!="auto":return ""
    if p["length"]!="auto" or p["continuation"] or p.get("correction"):return ""
    rows=examples(c,cfg.get("model",""),p["mode"])
    if len(rows)<4:return ""
    mark(t,71,72,74,76,79)
    if all(r["kind"]=="negative" for r in rows[:2]):
        mark(t,73)
        return ""
    # Compare two styles only with evidence for both. Do not infer success from silence.
    votes=[[r["kind"]=="positive" for r in rows if (r["chars"]>500)==long] for long in (False,True)]
    if min(map(len,votes))<2:return ""
    rates=[sum(v)/len(v) for v in votes]
    if abs(rates[0]-rates[1])<.5 or max(rates)<.75:return ""
    mark(t,68)
    name="развёрнутый" if rates[1]>rates[0] else "краткий"
    t["applied"].append("По явным отзывам для этой модели и режима выбран "+name+" формат.")
    return "Если задача и пожелания допускают, используй "+name+" формат."


def guidance(c,prompt,cfg):
    p=cfg["_royal_voice"]
    t=init_trace(cfg)
    mark(t,1,16,28,49,50,59,80)
    if preferences(c)["ttl"]:mark(t,41)
    if p["mode"]=="attentive":mark(t,26)
    if p.get("resume") or p.get("scene_followup") or p.get("social_act")=="gesture":mark(t,61,64)
    if p.get("correction"):mark(t,46)
    if p.get("continuation"):mark(t,43)
    t["cues"]=choose(prompt,p)
    rules=[GUIDES[n][1] for n in t["cues"]]
    for code,_ in p.get("growth_rules",[]):
        if code in growth.RULES and growth.permitted(code,p["mode"],p["config"]):
            t["applied"].append(growth.RULES[code])
            mark(t,67,79)
    if not (p.get("social_act") or p.get("work_override")):
        hint=learned(c,cfg,p,t)
        if hint:rules.append(hint)
    return "\nПодсказки к реплике, если совместимы с явным запросом. "+" ".join(rules) if rules else ""


def report(c):
    rows=c.execute("""SELECT t.answer_id,t.actions,t.cues,t.applied,t.created,f.kind
        FROM skill_trace t JOIN context_messages m ON m.id=t.answer_id
        LEFT JOIN (SELECT target_id,kind FROM royal_feedback JOIN context_messages ON id=source_id
                   WHERE kind IN ('positive','negative')) f ON f.target_id=t.answer_id
        ORDER BY t.answer_id DESC LIMIT 500""").fetchall()
    stats={}
    changes=[]
    for r in rows:
        for key in set(json.loads(r["actions"])+json.loads(r["cues"])):
            item=stats.setdefault(key,{"id":key,"uses":0,"positive":0,"negative":0})
            item["uses"]+=1
            if r["kind"]:item[r["kind"]]+=1
        if len(changes)<12 and r["applied"]!="[]":
            changes.append({"day":r["created"],"rules":json.loads(r["applied"])})
    ranked=sorted(stats.values(),key=lambda d:(-d["uses"],d["id"]))
    weak=[d for d in ranked if d["negative"]>=2 and d["negative"]>d["positive"] and d["id"] in GUIDES]
    goal=""
    if weak:
        target=max(weak,key=lambda d:d["negative"]-d["positive"])
        goal="Проверить приём «"+CATALOG[target["id"]][1]+"» на следующих ответах. "+GUIDES[target["id"]][1]
    return {"stats":ranked,"journal":changes,"goal":goal}


def preferences(c):
    return dict(c.execute("SELECT ttl,quiet_until FROM skill_preferences WHERE id=1").fetchone())


def change(c,body):
    op=body.get("op")
    now=int(time.time())
    if op=="remind":
        label=body.get("label")
        due=body.get("due")
        if not isinstance(label,str) or not 1<=len(label.strip())<=180 or type(due) is not int or not now<due<=now+366*86400:
            raise ValueError("Укажите текст и время в ближайшие 366 дней")
        if c.execute("SELECT COUNT(*) FROM skill_reminders").fetchone()[0]>=50:
            raise ValueError("Можно сохранить до 50 напоминаний")
        c.execute("INSERT INTO skill_reminders(due,label) VALUES(?,?)",(due,label.strip()))
    elif op=="dismiss" and type(body.get("id")) is int:
        c.execute("DELETE FROM skill_reminders WHERE id=?",(body["id"],))
    elif op=="quiet" and type(body.get("minutes")) is int and body["minutes"] in (0,60,480,1440):
        c.execute("UPDATE skill_preferences SET quiet_until=?",(now+60*body["minutes"] if body["minutes"] else 0,))
    elif op=="ttl" and type(body.get("days")) is int and body["days"] in (0,7,30,90):
        c.execute("UPDATE skill_preferences SET ttl=?",(body["days"],))
    else:raise ValueError("Неверное действие")
    return {"ok":True}


def reminders(c):
    return [dict(r) for r in c.execute("SELECT id,due,label FROM skill_reminders ORDER BY due,id")]


def due(c,now=None):
    now=int(time.time()) if now is None else now
    if preferences(c)["quiet_until"]>now:return None
    r=c.execute("SELECT id,label FROM skill_reminders WHERE due<=? ORDER BY due,id LIMIT 1",(now,)).fetchone()
    return dict(r) if r else None

LOCAL = {
 1:"Распознаны тип реплики и возможное продолжение разговора. Исходный текст сохранён.",
 2:"В запрос включена предыдущая переписка в пределах лимита контекста.",
 16:"Подобран режим общения по текстовым признакам. Это оценка интонации, а не определение чувств.",
 18:"В контекст возвращено переживание, которое вы явно попросили запомнить.",
 26:"Включён бережный тон с ограничением юмора и резких смен интонации.",
 28:"Настройки юмора и выразительности сопоставлены с режимом разговора.",
 31:"Найдена запись о событии из прошлой беседы.",
 32:"Добавлены подходящие записи долговременной памяти.",
 33:"Учтено явно указанное предпочтение.",
 34:"Найдена открытая договорённость.",
 35:"Для контекста отобраны сведения о проекте, задаче или цели.",
 36:"Диалог продолжен с учётом прошлых реплик.",
 37:"К записям добавлены даты, чтобы различать старые и новые сведения.",
 38:"Подходящие заметки отобраны поиском по словам и связям.",
 39:"Одинаковые записи объединяются, сохраняется ссылка на последний источник.",
 40:"Найдены противоречивые сведения. Варианты помечены как спорные.",
 41:"Установленный срок ограничивает подборку записей бесед. История сохраняется.",
 42:"При отборе заметок учитывались важность и совпадения с запросом.",
 43:"Распознано продолжение темы или добавлено сжатое содержание беседы.",
 44:"С записью передан номер исходного сообщения.",
 45:"Художественная сцена отделена от фактов в контексте.",
 46:"При подборе стиля учтена явная поправка.",
 47:"В разделе памяти записи упорядочены по времени и связаны с репликами.",
 48:"В контексте есть отложенная тема.",
 49:"Выбран постоянный образ Тэнамийоры, общий для моделей.",
 50:"Выбран профиль речи Королевы с учётом ваших настроек.",
 53:"В недавних ответах найдены одинаковые начала или обороты. Добавлена просьба их разнообразить.",
 59:"Выбран тон для текущей задачи или беседы.",
 61:"Продолжена художественная сцена с учётом предыдущего действия.",
 64:"Для продолжения восстановлено состояние сцены.",
 67:"Применено локальное правило из прошлых замечаний.",
 68:"Выбран формат с лучшей долей явных положительных отзывов.",
 69:"В обзоре навыков подсчитываются применения и отзывы.",
 70:"Повторившееся замечание учтено в этом режиме.",
 71:"Сопоставлены отзывы на краткие и подробные ответы.",
 72:"Проверены последние оценки выбранного режима.",
 73:"Две последние оценки отрицательные. Формат по отзывам не навязывается.",
 74:"Отзывы отобраны отдельно для модели и режима общения.",
 76:"Учитываются явные отзывы на ответы. Молчание не считается одобрением.",
 77:"При повторяющихся отрицательных отзывах предлагается цель для проверки.",
 78:"Журнал в обзоре показывает применённые правила и даты.",
 79:"Проверены условия, при которых разрешена адаптация.",
 80:"Правила адаптации не меняют постоянный образ и системные ограничения.",
 81:"Реплика создана локально при открытом чате и разрешённой инициативе.",
 82:"Для начала разговора выбрана незавершённая тема.",
 86:"Напоминание показывается в открытом чате, когда вы не печатаете.",
 87:"Для инициативы действуют тихие часы и суточный интервал.",
 88:"Автоматическое начало беседы отключено или приостановлено."
}

def check_answer(c,aid,text,cfg):
    """Check observable form only. Never infer factual correctness or replace an answer."""
    t=init_trace(cfg)
    checks=[]
    paragraphs=[rd.clean(v) for v in re.split(r"\n\s*\n",text) if len(v.strip())>=80]
    if len(paragraphs)>1 and "```" not in text:
        checks.append("Есть повторяющиеся абзацы." if len(set(paragraphs))<len(paragraphs)
                      else "Среди длинных абзацев нет точных повторов.")
    selected=t.get("numbers",[])
    if selected:
        seen={int(n) for n in re.findall(r"(?m)^\s*(?:\|\s*|\*\*)?(\d{1,2})(?:[.)]|\s*\|)",text)}
        missing=[str(n) for n in selected if n not in seen]
        checks.append("Нет явных номеров в ответе — "+", ".join(missing)+"." if missing else
                      "Все выбранные номера встречаются в ответе.")
    if not checks:return
    c.execute("INSERT OR REPLACE INTO skill_checks VALUES(?,?)",(aid,json.dumps(checks,ensure_ascii=False)))
    c.execute("DELETE FROM skill_checks WHERE answer_id NOT IN (SELECT answer_id FROM skill_trace)")
    c.execute("UPDATE ui_revision SET revision=revision+1 WHERE id=1")
    c.execute("UPDATE message_revision SET revision=(SELECT revision FROM ui_revision WHERE id=1) WHERE message_id=?",(aid,))
