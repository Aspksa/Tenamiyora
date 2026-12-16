"""Local observations of advice that the user explicitly tried. No model calls."""
import json
import re
import royal_growth

_VERDICTS = {
    "не сработало": "failed", "не помогло": "failed", "твой совет не сработал": "failed",
    "твой совет не помог": "failed", "попробовал не сработало": "failed", "попробовал не помогло": "failed",
    "сработало": "helped", "это помогло": "helped", "вот так помогло": "helped",
    "твой совет помог": "helped", "попробовал получилось": "helped", "попробовал сработало": "helped",
}
_ADVICE = re.compile(r"(?:^|[.!?:\n])\s*(?:[-*]\s*|\d+[.)]\s*)?(?:попробуй(?:те)?|"
                     r"советую|рекомендую|для начала|сначала|я бы|вместо этого|"
                     r"проверь(?:те)?|открой(?:те)?|перезапусти(?:те)?|сравни(?:те)?)\s+")
_METHODS = {
    "logs": (r"\b(?:журнал\w*|лог[аиов]*)\b", "Сначала проверь журнал и точный текст ошибки."),
    "restart": (r"\b(?:перезапуст\w*|перезагруз\w*)\b", "Рассмотри перезапуск, если он безопасен и подходит к симптомам."),
    "permissions": (r"\b(?:разрешени\w*|прав[ао]\s+доступа)\b", "Сначала проверь разрешения и доступ."),
    "source": (r"\b(?:первоисточник\w*|исходн\w+\s+(?:документ\w*|данн\w*))\b", "Начни со сверки с исходным документом или данными."),
    "compare": (r"\b(?:сравни\w*|сопостав\w*|сверь\w*)\b", "Сравни доступные варианты или показания на одних условиях."),
}
_STOP = frozenset("как что почему если когда какой где надо нужно сделай можно скажи помоги снова этот этой хочу проблема решить ошибка решение совет работает запустить".split())


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS royal_outcomes (
        feedback_id INTEGER PRIMARY KEY, advice_id INTEGER UNIQUE NOT NULL, task_id INTEGER NOT NULL,
        verdict TEXT NOT NULL CHECK(verdict IN ('helped','failed')), method TEXT NOT NULL,
        revoked INTEGER NOT NULL DEFAULT 0
    )""")


def clean(text):
    return " ".join(re.findall(r"[а-яa-z0-9]+", text.casefold().replace("ё","е")))


def verdict(text):
    return _VERDICTS.get(clean(text)) if len(text) <= 90 and not any(ch in text for ch in '?«»"') else None


def terms(text):
    return {word for word in clean(text).split() if len(word) >= 4 and word not in _STOP}


def record(c,user_id,prompt,opts):
    result=verdict(prompt)
    if not result or not royal_growth.enabled(c) or any(opts.get(k) for k in ("attachments","agent","skill")):
        return
    pair=c.execute("""SELECT j.user_id,j.answer_id,j.status,u.content task,a.content advice,t.domain
        FROM messages a JOIN chat_jobs j ON j.answer_id=a.id JOIN messages u ON u.id=j.user_id
        JOIN soul_turns t ON t.answer_id=a.id
        WHERE a.id=(SELECT max(id) FROM messages WHERE id<?)""",(user_id,)).fetchone()
    if not pair or pair["status"]!="done" or pair["domain"] not in ("work","dialogue"):return
    task_id=pair["user_id"]
    linked=c.execute("SELECT task_id FROM royal_outcomes WHERE feedback_id=? AND verdict='failed' AND revoked=0",
                     (task_id,)).fetchone()
    if linked:
        task_id=linked[0]
    elif not re.match(r"\s*(?:как|что\s+(?:сделать|проверить|попробовать|лучше)|посоветуй|подскажи)\b",pair["task"],re.I):
        return
    a=pair["advice"].casefold().replace("ё","е")
    match=_ADVICE.search(a)
    if not match:return
    # Carry only one recognized method, not lists with competing explanations.
    methods=[key for key,(pattern,_) in _METHODS.items() if re.search(pattern,a)]
    method=methods[0] if len(methods)==1 else ""
    c.execute("INSERT OR IGNORE INTO royal_outcomes(feedback_id,advice_id,task_id,verdict,method) VALUES(?,?,?,?,?)",
              (user_id,pair["answer_id"],task_id,result,method))
    c.execute("DELETE FROM royal_outcomes WHERE feedback_id IN (SELECT feedback_id FROM royal_outcomes ORDER BY feedback_id DESC LIMIT -1 OFFSET 250)")


def live(c):
    return c.execute("""SELECT x.*,t.content task,a.content advice,f.content feedback,f.created
        FROM royal_outcomes x JOIN messages t ON t.id=x.task_id
        JOIN messages a ON a.id=x.advice_id JOIN messages f ON f.id=x.feedback_id
        ORDER BY x.feedback_id DESC""")


def snapshot(c):
    return [dict(r) | {"task":r["task"][:180],"advice":r["advice"][:220],"feedback":r["feedback"][:90]}
            for r in list(live(c))[:12]]


def revoke(c,feedback_id):
    if type(feedback_id) is not int or not 1<=feedback_id<2**53:raise ValueError("Неверный номер урока")
    c.execute("UPDATE royal_outcomes SET revoked=1 WHERE feedback_id=?",(feedback_id,))


def context(c,prompt,before,policy,opts):
    if (verdict(prompt) or not royal_growth.enabled(c) or policy.get("mode") not in ("work","intellectual","royal")
        or policy.get("config",{}).get("adaptation")!="auto" or any(opts.get(k) for k in ("attachments","agent","skill"))):
        return ""
    if not re.match(r"\s*(?:как|что\s+(?:сделать|проверить|попробовать|лучше)|посоветуй|подскажи)\b",prompt,re.I):
        return ""
    query=terms(prompt)
    if len(query)<2:return ""
    by_method={}
    for row in live(c):
        if row["revoked"] or row["feedback_id"]>=before or row["method"] not in _METHODS:continue
        origin=terms(row["task"])
        if len(origin & query)<2 or len(origin & query)/len(origin | query)<0.6:continue
        by_method.setdefault(row["method"],row["verdict"])
    if not by_method:return ""
    data=[{"result":result,"hint":_METHODS[key][1]} for key,result in by_method.items()]
    return ("\nЛокальные наблюдения по похожей задаче (не доказательство): "+
            json.dumps(data,ensure_ascii=False)+
            ". Подход с helped рассмотри первым, только если он применим к новым условиям. failed не повторяй без новой причины. Текущая просьба важнее прошлого опыта.")
