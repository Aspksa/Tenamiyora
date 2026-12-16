"""Local-only royal control center. No model calls or mutable identity."""
import royal_skills
import royal_companion
import queen
import royal_dialogue as rd
import personality
import composer
import royal_evolution as evolution
import royal_bond
import royal_dashboard
import royal_growth
import royal_outcomes
import royal_initiative
import royal_intelligence
import royal_soul
import living_memory
import hashlib
import json

TABS={"overview","tools","identity","dialogue","memory","mood","agents","skills","development","goals","settings"}

def save_style(c,body):
    reset=body.get("reset",False)
    changes=body.get("settings",{})
    if type(reset) is not bool or not isinstance(changes,dict) or (reset and changes):
        raise ValueError("Некорректные настройки")
    if reset:changes=rd.DEFAULTS
    for k,v in changes.items():
        if k not in rd.ALLOWED or not isinstance(v,str) or v not in rd.ALLOWED[k]:
            raise ValueError("Недопустимое значение настройки")
    previous=rd.settings(c)
    for k,v in changes.items():
        if previous[k]!=v:
            c.execute("UPDATE dialogue_settings SET value=? WHERE key=?",(v,k))
            c.execute("INSERT INTO dialogue_preferences(key,value,source_id) VALUES(?,?,NULL)",(k,v))
    c.execute("DELETE FROM dialogue_preferences WHERE id IN (SELECT id FROM dialogue_preferences ORDER BY id DESC LIMIT -1 OFFSET 200)")
    return rd.settings(c)

def read(c,tab,agent="",skill="",days=30):
    if days==0 and type(days) is int:days=royal_dashboard.auto_period(c)
    royal_dashboard.validate_period(days)
    if tab not in TABS:raise ValueError("Неизвестный раздел")
    if tab=="overview":
        data=read(c,"development",agent,skill,days)
        data["traits"]=dict(queen.TRAITS)
        data["growth"]=royal_growth.snapshot(c)
        data["outcomes"]=royal_outcomes.snapshot(c)
        q=c.execute("SELECT COUNT(*) total,COALESCE(SUM(drift),0) drift,COALESCE(SUM(repaired),0) repaired FROM (SELECT drift,repaired FROM royal_voice_quality ORDER BY answer_id DESC LIMIT 40)").fetchone()
        data["voice_quality"]=dict(q)
        data["initiative"]=royal_initiative.snapshot(c)
        data["memory_health"]=living_memory.health(c)
        data["intelligence"]=royal_intelligence.snapshot(c)
        data["skill_report"]=royal_skills.report(c)
        data["companion"]=royal_companion.snapshot(c)
        data["soul"]=royal_soul.snapshot(c)
        data["soul"]["model_quality"]=[dict(r) for r in c.execute("""SELECT e.model,COUNT(*) total,SUM(q.drift) drift,SUM(q.repaired) repaired FROM royal_voice_quality q JOIN royal_experience e ON e.answer_id=q.answer_id GROUP BY e.model ORDER BY total DESC LIMIT 10""")]
        return data
    if tab=="tools":
        data=read(c,"agents",agent,skill,days)
        data["agent_data"]={k:data.pop(k) for k in ("roles","selected","usage","role_period")}
        skills=read(c,"skills",agent,skill,days)
        data["skill_data"]={k:skills[k] for k in ("roles","selected","usage","role_period")}
        return data
    state=dict(c.execute("SELECT mood,intensity,turns,successes,errors,stopped FROM queen_state WHERE id=1").fetchone())
    result={"name":personality.NAME,"version":personality.VERSION,"state":state}
    if tab in ("identity","mood","development"):
        result["dashboard"]=royal_dashboard.metrics(c,days)
    if tab in ("identity","mood"):result["traits"]=dict(queen.TRAITS)
    if tab in ("dialogue","settings"):
        result["dialogue"]=rd.snapshot(c)
    if tab=="memory":
        result["preferences"]=royal_skills.preferences(c)
        result["reminders"]=royal_skills.reminders(c)
        result["timeline"]=royal_companion.notes(c)
        result["goals"]=read(c,"goals",agent,skill,days)["facts"]
        result["counts"]=dict(c.execute("SELECT status,COUNT(*) FROM queen_facts GROUP BY status"))
        result["graph"]=evolution.memory_map(c)
        result["bond"]=royal_bond.timeline(c)
        result["memory_count"]=c.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        result["facts"]=[dict(r) for r in c.execute("SELECT category,key,value,status,created FROM queen_facts WHERE status IN ('active','conflict') ORDER BY id DESC LIMIT 50")]
        result["memories"]=[dict(r) for r in c.execute("SELECT substr(content,1,400) content,created FROM memories ORDER BY id DESC LIMIT 20")]
    if tab=="goals":
        result["facts"]=[dict(r) for r in c.execute("SELECT category,key,value,status,created FROM queen_facts WHERE category IN ('task','goal','project') AND status IN ('active','completed','conflict') ORDER BY id DESC LIMIT 50")]
    if tab in ("agents","skills"):
        result["roles"]=composer.AGENTS if tab=="agents" else composer.SKILLS
        result["selected"]=agent if tab=="agents" else skill
        column="agent" if tab=="agents" else "skill"
        result["role_period"]=royal_dashboard.role_metrics(c,column,days)
        result["usage"]=dict(c.execute(f"SELECT {column},COUNT(*) FROM queen_events GROUP BY {column}"))
    if tab=="development":
        result["analytics"]=evolution.analytics(c)
        result["analytics"]["models"]=royal_dashboard.role_metrics(c,"model",days)
        result["analytics"]["agents"]=royal_dashboard.role_metrics(c,"agent",days)
        result["analytics"]["skills"]=royal_dashboard.role_metrics(c,"skill",days)
        result["bond"]=royal_bond.timeline(c)
        result["reflection"]=personality.reflection_stats(c,agent,skill)
        result["dialogue"]=rd.snapshot(c)
        result["versions"]=[dict(r) for r in c.execute("SELECT version,created FROM queen_versions ORDER BY created,version")]
        result["events"]=[dict(r) for r in c.execute("SELECT kind,mood,mode,agent,skill,created FROM queen_events ORDER BY rowid DESC LIMIT 30")]
        result["daily"]=[dict(r) for r in c.execute("SELECT substr(created,1,10) day,COUNT(*) total,SUM(kind='done') completed FROM queen_events GROUP BY day ORDER BY day DESC LIMIT 14")][::-1]
        result["strategies"]=[dict(r) for r in c.execute("SELECT code,status FROM queen_strategies ORDER BY code")]
    return result

def response(c,tab,agent="",skill="",days=0,known=""):
    """Conditional local response: do not transfer the same snapshot repeatedly."""
    if not isinstance(known,str) or len(known)>64:raise ValueError("Некорректная версия панели")
    data=read(c,tab,agent,skill,days)
    revision=hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    if known==revision:return {"revision":revision,"unchanged":True}
    return dict(data,revision=revision)
