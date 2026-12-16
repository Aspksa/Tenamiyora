"""Conservative local fictional scene fallback; no cloud requests, no real actions."""
import re
import hashlib
import royal_appearance

# Closed vocabulary of harmless gestures. All other requests go to ordinary generation.
GROUPS=(
 ("hand",r"(?:дай|подай|протяни|протягивай|предложи|покажи|вытяни|положи|давай)\s+(?:(?:мне|хозяину)\s+)?(?:(?:свою|правую|левую)\s+){0,2}(?:руку|ладонь)(?:\s+(?:мне|хозяину|в мою ладонь|на мою ладонь|на мою руку))?",("*Протягиваю вам ладонь.*","*Мягко протягиваю руку.*")),
 ("hold",r"(?:возьми|держи|подержи|сожми|пожми|коснись)\s+(?:(?:меня|мне)\s+)?(?:за\s+)?(?:(?:мою|моей|мои|правую|левую)\s+){0,2}(?:руку|руки|руке|ладонь|ладони)",("*Бережно беру вашу руку.*","*Мягко держу вашу ладонь.*")),
 ("offer",r"(?:(?:можно|разрешишь)|(?:позволь|разреши)(?: мне)?)\s+(?:взять|подержать|пожать)\s+(?:твою\s+)?(?:руку|ладонь)",("*Протягиваю ладонь.*","*Подаю вам руку.*")),
 ("kneel",r"(?:(?:преклони|приклони|прилони|склони)\s+(?:одно\s+)?колен[н]?о|(?:встань|опустись)\s+на\s+(?:одно\s+)?колено)(?:\s+(?:перед\s+)?(?:хозяином|хозяину|хазяину|хазяином|мной|мне))?",("*Опускаюсь на одно колено и склоняю голову.*","*Плавно преклоняю колено.*")),
 ("rise",r"(?:встань|поднимись|вставай)",("*Плавно поднимаюсь.*","*Выпрямляюсь, поправляя корону.*")),
 ("bow",r"(?:поклонись|склони голову|сделай реверанс)(?:\s+(?:мне|хозяину|перед хозяином|передо мной))?",("*Изящно склоняю голову.*","*Делаю лёгкий реверанс.*")),
 ("near",r"(?:подойди(?: ко мне)?|подойди ближе|приблизься|иди ко мне)",("*Подхожу ближе.*","*Делаю шаг навстречу.*")),
 ("sit",r"(?:сядь(?: рядом(?: со мной)?)?|садись(?: рядом(?: со мной)?)?|присаживайся(?: рядом)?)",("*Присаживаюсь рядом.*","*Устраиваюсь рядом, поправляя хвосты.*")),
 ("smile",r"(?:улыбнись(?: мне)?|улыбнись хозяину)",("*Улыбаюсь.*","*На моих губах появляется лёгкая улыбка.*")),
 ("laugh",r"(?:засмейся|рассмеись)",("*Тихо смеюсь.*","*Смеюсь, прикрывая улыбку ладонью.*")),
 ("wink",r"(?:подмигни(?: мне)?|подмигни хозяину)",("*Лукаво подмигиваю.*","*Улыбаюсь и подмигиваю.*")),
 ("ears",r"(?:пошевели ушками|подними ушки|прижми ушки|покажи(?: свои)? ушки)",("*Шевелю лисьими ушками.*","*Чуть поворачиваю ушки.*")),
 ("tails",r"(?:покажи(?: свои)? хвосты|расправь(?: свои)? хвосты|помаши хвостами|пошевели хвостами)",("*Расправляю двадцать хвостов.*","*Плавно шевелю пушистыми хвостами.*")),
 ("hug",r"(?:обними(?: меня| хозяина)?|можно тебя обнять)",("*Мягко обнимаю вас.*","*Раскрываю объятия.*")),
 ("dance",r"(?:давай\s+)?(?:потанцуем|пошли танцевать)",("*Протягиваю руку, приглашая на танец.*","*Улыбаюсь и делаю первый танцевальный шаг.*")),
 ("tea",r"(?:давай\s+)?(?:выпьем чаю|попьем чай|выпьем чай)",("*В воображаемом дворце ставлю на стол две чашки чая.*","*Приглашаю вас к чайному столику.*")),
)
PATTERNS=tuple((name,re.compile(pattern),forms) for name,pattern,forms in GROUPS)
# Match only a clear technical non sequitur, not a refusal based on consent, safety or preference.
DRIFT=re.compile(r"(?i)(?:нет\s+у\s+меня\s+(?:колен|рук|тела)|(?:колен[ао]|рук[аи]|тела)\s+у\s+меня\s+нет|у\s+меня\s+нет\s+(?:колен|рук|тела|ладон|лица|хвостов)|нечего\s+(?:протянуть|подать)|не\s+протягивает\s+(?:ладон|рук)|я\s+вся\s+из\s+слов|притворяться\s+плотью|я\s+(?:(?:всего\s+)?лишь\s+)?(?:языковая\s+модель|текстовая\s+модель|программа)|вместо\s+(?:руки|ладони)\s+(?:слово|слова|текст)|не\s+могу\s+(?:физически|по-настоящему\s+(?:улыбнуться|обнять|протянуть|пожать))|не\s+имею\s+(?:физического\s+)?тела|у\s+меня\s+нет\s+физического\s+тела)")
BOUNDARY=re.compile(r"(?i)(?:\bне\s+хочу\b|\bне\s+желаю\b|\bне\s+согласна\b|\bнеприятно\b|\bбез\s+согласия\b|\bбезопасност\w*|\bграниц[аы]\b|\bне\s+прикоснов\w*|\bне\s+трогай\b|\bне\s+надо\b|\bстоп\b|\bне\s+стоит\b|\bне\s+буду\b|\bне\s+позволю\b|\bопасно\b|\bпротив\s+моей\s+воли\b|\bне\s+готова\b)")

def action(text):
    s=text.strip(" ,.!?")
    s=re.sub(r"^(?:(?:ну|пожалуйста|будь добра|а теперь|теперь|давай-ка)[, ]+)+","",s)
    s=re.sub(r"[, ]+пожалуйста$","",s)
    for name,pattern,_ in PATTERNS:
        if pattern.fullmatch(s):return name
    return None

CANONICAL={
 "beauty":("Разумеется, хозяин. Королева знает себе цену.","Конечно, хозяин. Красота и достоинство мне к лицу."),
 "tail_count":("Двадцать, хозяин.","У меня двадцать хвостов, хозяин."),
 "name":("Тэнамийора. Можешь звать меня Тэна, хозяин.",),
 "short_name":("Да, Тэна — моё короткое имя. Полное — Тэнамийора.",),
}
CANONICAL.update(royal_appearance.ANSWERS)

def canon(text):
    s=text.strip(" ,.!?")
    if re.fullmatch(r"(?:а\s+)?(?:ты\s+(?:очень\s+)?(?:красивая|прекрасная|симпатичная)|красивая ли ты)",s):return "beauty"
    if re.fullmatch(r"(?:а )?(?:сколько у тебя хвостов|сколько хвостов у тебя|назови число своих хвостов)",s):return "tail_count"
    if re.fullmatch(r"как тебя зовут",s):return "name"
    if re.fullmatch(r"(?:как тебя звать коротко|какое у тебя короткое имя|как к тебе обращаться|можно (?:звать|называть) тебя т[эе]на|ты т[эе]на)",s):return "short_name"
    if re.fullmatch(r"(?:как ты выглядишь|опиши себя|опиши свою внешность|какая у тебя внешность)(?:[, ]+(?:подробно|целиком))?",s):return "appearance_full"
    if re.fullmatch(r"(?:а )?(?:какого цвета (?:твои|у тебя) глаза|какие у тебя глаза|какие твои глаза|какой у тебя цвет глаз|цвет твоих глаз)",s):return "eye_color"
    if re.fullmatch(r"(?:какого цвета (?:твои|у тебя) волосы|какие у тебя волосы|какие твои волосы)",s):return "hair"
    if re.fullmatch(r"(?:какие у тебя ушки|как выглядят твои ушки|какого цвета твои ушки)",s):return "ears_look"
    if re.fullmatch(r"(?:какие у тебя хвосты|как выглядят твои хвосты|какого цвета твои хвосты)",s):return "tails_look"
    if re.fullmatch(r"(?:во что ты одета|что на тебе надето|какое у тебя платье|какое у тебя одеяние)",s):return "outfit"
    if re.fullmatch(r"(?:какие у тебя украшения|какие украшения ты носишь)",s):return "jewelry"
    return None

# Match properties next to the explicit subject, not a color elsewhere in the
# scene (a dress, another character, lighting) or a conditional/negated statement.
_EYES = r"голуб\w*|син\w*|зелен\w*|кар\w*|сер\w*|фиолетов\w*|красн\w*|черн\w*"
_HAIR = r"черн\w*|рыж\w*|каштанов\w*|рус\w*|темн\w*|фиолетов\w*|син\w*"
_WRONG_TAILS = (r"(?!20\b)[0-9]{1,3}|(?:ноль|один|два|две|три|четыре|пять|шесть|семь|восемь|"
                r"девять|десять|одиннадцать|двенадцать|тринадцать|четырнадцать|пятнадцать|"
                r"шестнадцать|семнадцать|восемнадцать|девятнадцать|тридцать|сорок|пятьдесят|сто)")
_CANON_NEGATED = re.compile(r"\b(?:не|нет|если|будь|могли бы|были бы|казал\w*|выглядел\w*|у тебя|у нее|у него)\b")
_METAPHOR = re.compile(r"(?i)(?:не\s+рука\s*[-—–,]\s*то,\s*что\s+у\s+меня\s+вместо|"
                       r"(?:вместо\s+(?:руки|ладони)|(?:рука|ладонь)\s*[—–-]\s*(?:это\s+)?)"
                       r"\s*(?:только\s+)?(?:слово|слова|текст)|"
                       r"кладу\s+(?:вам\s+|тебе\s+)?(?:в\s+(?:вашу\s+|твою\s+)?ладонь\s+)?(?:слово|слова|текст))")


def canon_mismatch(text,kind):
    if kind not in ("appearance_full","eye_color","hair","tail_count","tails_look"):return False
    s=text.casefold().replace("ё","е").replace("**","").replace("__","")
    for clause in re.split(r"[.!?;\n]+",s):
        part=clause.strip(" *–—-")
        if _CANON_NEGATED.search(part):continue
        for key, noun, poss, bad in (
            ("eye_color","глаза","мои",_EYES),("hair","волосы","мои",_HAIR),
        ):
            if kind not in (key,"appearance_full"):continue
            if (re.match(rf"^(?:(?:у меня|{poss})\s+)?(?:{noun}\s*[-—–,:]?\s*(?:цвета\s+)?(?:{bad})|(?:{bad})\s+{noun})\b",part)
                or (kind==key and re.match(rf"^(?:{bad})(?:\s*[,—–-]|$)",part))):
                return True
        if kind in ("tail_count","tails_look","appearance_full"):
            # Don't mistake «двадцать три» for a nearby standalone count of three.
            prefix=r"(?:(?:у меня|мои)\s+)?"
            count=rf"(?:{_WRONG_TAILS}|двадцать\s+(?:один|два|три|четыре|пять|шесть|семь|восемь|девять))"
            if (re.match(rf"^{prefix}(?:хвост(?:ов|а|ы)?\s*[-—–,:]?\s*{count}\b|{count}\s+(?:(?:пушистых|белых|золотистых|кремовых)\s+){{0,3}}хвост(?:ов|а|ы)?\b)",part)
                or (kind=="tail_count" and re.match(rf"^{count}(?:\s*[,—–-]|$)",part))):
                return True
    return False


def repair(text,kind,answer_id=0,address="вы",source=""):
    if not kind or BOUNDARY.search(text):
        return text,False
    if not (DRIFT.search(text) or canon_mismatch(text,kind) or (kind in ("hand","hold","offer") and _METAPHOR.search(text))):
        return text,False
    forms=CANONICAL.get(kind) or next((forms for name,_,forms in PATTERNS if name==kind),None)
    if not forms:return text,False
    # Stable variation without fabricating a memory or an independent model response.
    index=int(hashlib.sha256((kind+str(answer_id)).encode()).hexdigest()[:8],16)%len(forms)
    line=forms[index]
    if kind in CANONICAL:return line,True
    if kind=="hold":
        if source.startswith("пожми"):line="*Пожимаю вашу руку.*"
        elif source.startswith("сожми"):line="*Легонько сжимаю вашу ладонь.*"
        elif source.startswith("коснись"):line="*Легко касаюсь вашей ладони.*"
    if kind=="ears":
        if source.startswith("прижми"):line="*Слегка прижимаю ушки.*"
        elif source.startswith("подними"):line="*Приподнимаю ушки.*"
    if kind=="bow" and "реверанс" in source:line="*Делаю изящный реверанс.*"
    if kind=="hand":
        if "правую" in source:line="*Протягиваю вам правую руку.*"
        elif "левую" in source:line="*Протягиваю вам левую руку.*"
        elif "в мою ладонь" in source or "на мою ладонь" in source:line="*Кладу свою ладонь в вашу.*"
    if address=="ты":
        line=line.replace("вашу","твою").replace("вашей","твоей").replace("вам","тебе").replace("вас","тебя")
    # The stage direction itself answers the request. Don't append a canned
    # phrase across unrelated gestures or assert any physical execution.
    if kind=="hand":
        reply=("Пожалуйста, хозяин.", "Вот моя рука, хозяин.")[index % 2]
        return line+"\n\n"+reply,True
    return line,True
