"""Read-only local dashboard aggregates; no model calls."""
from datetime import datetime, timedelta, timezone

PERIODS=(7,30,90)

def auto_period(c,today=None):
    today=today or datetime.now(timezone.utc).date()
    count=c.execute("SELECT COUNT(*) FROM royal_experience WHERE created>=? AND created<?",((today-timedelta(days=6)).isoformat(),(today+timedelta(days=1)).isoformat())).fetchone()[0]
    if count>=14:return 7
    count=c.execute("SELECT COUNT(*) FROM royal_experience WHERE created>=? AND created<?",((today-timedelta(days=29)).isoformat(),(today+timedelta(days=1)).isoformat())).fetchone()[0]
    return 30 if count>=5 else 90


def validate_period(days):
    if type(days) is not int or days not in PERIODS:
        raise ValueError("Период: 7, 30 или 90 дней")
    return days

def metrics(c,days=30,today=None):
    days=validate_period(days)
    today=today or datetime.now(timezone.utc).date()
    first=today-timedelta(days=days-1)
    start=first.isoformat()
    end=(today+timedelta(days=1)).isoformat()
    args=(start,end)
    daily={r["day"]:dict(r) for r in c.execute("""SELECT substr(created,1,10) day,COUNT(*) total,
       SUM(status='done') completed,SUM(status='error') errors,SUM(status='stopped') stopped
       FROM royal_experience WHERE created>=? AND created<? GROUP BY day""",args)}
    series=[daily.get(day,{"day":day,"total":0,"completed":0,"errors":0,"stopped":0})
       for day in ((first+timedelta(days=i)).isoformat() for i in range(days))]
    totals={key:sum(row[key] for row in series) for key in ("total","completed","errors","stopped")}
    moods=[dict(r) for r in c.execute("""SELECT mood name,COUNT(*) total FROM queen_events
        WHERE created>=? AND created<? GROUP BY mood ORDER BY total DESC,mood""",args)]
    feedback=[dict(r) for r in c.execute("""SELECT kind name,COUNT(*) total FROM royal_feedback
        WHERE created>=? AND created<? GROUP BY kind ORDER BY total DESC,kind""",args)]
    latency={r["day"]:dict(r) for r in c.execute("""SELECT substr(created,1,10) day,
       CAST(ROUND(AVG(elapsed_ms)) AS INTEGER) ms,COUNT(*) samples FROM personality_reflections
       WHERE created>=? AND created<? AND status='done' GROUP BY day""",args)}
    timing=[latency.get(r["day"],{"day":r["day"],"ms":None,"samples":0}) for r in series]
    # Multiple rules can affect one answer. Ignore incomplete and stopped jobs.
    used=dict(c.execute("""SELECT substr(m.created,1,10),COUNT(DISTINCT m.id)
        FROM growth_usage u JOIN context_messages m ON m.id=u.answer_id
        WHERE m.role='assistant' AND m.created>=? AND m.created<?
        GROUP BY substr(m.created,1,10)""",args))
    development=[{"day":r["day"],"total":used.get(r["day"],0)} for r in series]
    memory=dict(c.execute("SELECT status,COUNT(*) FROM queen_facts GROUP BY status"))
    return {"days":days,"start":start,"end":today.isoformat(),"series":series,"development":development,"totals":totals,
       "moods":moods,"feedback":feedback,"timing":timing,"memory":memory,
       "memory_count":c.execute("SELECT COUNT(*) FROM memories").fetchone()[0],
       "message_count":c.execute("SELECT COUNT(*) FROM messages").fetchone()[0],
       "episode_count":c.execute("SELECT COUNT(*) FROM bond_episodes e JOIN messages m ON m.id=e.source_id").fetchone()[0]}

def role_metrics(c,kind,days=30):
    validate_period(days)
    if kind not in ("agent","skill","model"):raise ValueError("Недопустимая роль")
    start=(datetime.now(timezone.utc).date()-timedelta(days=days-1)).isoformat()
    end=(datetime.now(timezone.utc).date()+timedelta(days=1)).isoformat()
    return [dict(r) for r in c.execute(f"""SELECT {kind} name,COUNT(*) total,
       SUM(status='done') completed,SUM(status='error') errors,SUM(status='stopped') stopped
       FROM royal_experience WHERE created>=? AND created<? GROUP BY {kind}
       ORDER BY total DESC,{kind} LIMIT 20""",(start,end))]
