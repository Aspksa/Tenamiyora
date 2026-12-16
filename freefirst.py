"""Free model routing, conservative public tariff discovery and no replay."""
import json
import re
import time
import threading
import urllib.request
from html.parser import HTMLParser
import model_catalog

LOCK=threading.RLock()
TTL=600

class Table(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[]
        self.row=None
        self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=="tr":
            self.row=[]
        elif tag in ("td","th") and self.row is not None:
            self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:
            self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell=None
        elif tag=="tr" and self.row is not None:
            self.rows.append(self.row)
            self.row=None
            self.cell=None

def parse_free(html):
    parser=Table()
    parser.feed(html)
    result=set()
    for row in parser.rows:
        if len(row)<3 or row[1].lower()!="llm":
            continue
        mid=row[0]
        label=row[2].lower()
        if re.fullmatch(r"[\w.-]+/[\w.:-]+",mid) and re.search(r"\bбесплатно\s*[,;.]?\s*модель\s+в\s+стадии\s+preview\b",label) and not re.search(r"\bплатн\w*|выходн|входн|только",label):
            result.add(mid)
    return sorted(result)

def read_public():
    req=urllib.request.Request(model_catalog.SOURCE,headers={"User-Agent":"Tenamiyora/0.3"})
    with urllib.request.urlopen(req,timeout=12) as res:
        if not res.geturl().startswith("https://cloud.ru/"):
            raise ValueError("Unexpected origin")
        data=res.read(4000001)
    if len(data)>4000000:
        raise ValueError("Catalog too large")
    return parse_free(data.decode("utf-8"))

def get(cfg,key,default):
    try:
        return json.loads(cfg.get(key,""))
    except (ValueError,TypeError):
        return default

def store(core,key,value):
    with core.db() as c:
        c.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,json.dumps(value,ensure_ascii=False)))

def prices(core,force=False):
    with LOCK:
        old=get(core.config(),"free_prices",{})
        if not force and 0<=time.time()-old.get("checked",0)<TTL:
            return old
        try:
            result={"checked":time.time(),"ids":read_public(),"ok":True,"error":""}
        except Exception:
            result={"checked":time.time(),"ids":[],"ok":False,"error":"Не удалось подтвердить бесплатность Cloud.ru"}
        store(core,"free_prices",result)
        return result

def rank(cards,ids,cooldowns=None,now=None):
    now=time.time() if now is None else now
    cooldowns=cooldowns or {}
    return sorted([c for c in cards if c["id"] in ids and c["role"]=="llm" and cooldowns.get(c["id"],0)<=now],key=lambda c:(-len(c.get("features",[])),-(c.get("context") or 0),c["id"]))

def attach(core,cards,force=False):
    p=prices(core,force)
    allowed=set(p["ids"]) if p["ok"] else set()
    ranked=rank(cards,allowed,get(core.config(),"free_cooldowns",{}))
    ranks={c["id"]:i+1 for i,c in enumerate(ranked)}
    for c in cards:
        c["free_snapshot_current"]=c["id"] in allowed
        c["free_preview"]=c["id"] in allowed or c.get("free_preview",False)
        c["free_rank"]=ranks.get(c["id"])
    return p,ranked

def route(core,cfg):
    if cfg.get("free_first")!="1":
        return cfg
    if not cfg.get("api_key"):
        raise ValueError("Подключите Cloud.ru")
    cache=get(cfg,"available_models",{})
    if not 0<=time.time()-cache.get("checked",0)<900:
        data=core.cloud("/models",key=cfg["api_key"])
        if not isinstance(data,dict) or not isinstance(data.get("data"),list):
            raise ValueError("Некорректный каталог Cloud.ru")
        cache={"checked":time.time(),"cards":model_catalog.catalog(data["data"])}
        if cfg["api_key"]==core.config().get("api_key"):
            store(core,"available_models",cache)
    p,ranked=attach(core,cache.get("cards",[]))
    if not p["ok"] or not ranked:
        raise ValueError("Free First: нет доступной модели с подтверждённым бесплатным Preview. Запрос не отправлен.")
    return dict(cfg,model=ranked[0]["id"],embedding_model="")

def cooldown(core,model,code):
    if code not in (404,429,500,502,503,504):
        return
    with LOCK:
        values=get(core.config(),"free_cooldowns",{})
        values={k:v for k,v in values.items() if isinstance(v,(int,float)) and v>time.time()}
        values[model]=time.time()+120
        store(core,"free_cooldowns",values)

def status(core):
    cfg=core.config()
    p=get(cfg,"free_prices",{})
    return {"enabled":cfg.get("free_first")=="1","analysis":cfg.get("free_analysis")=="1","checked":p.get("checked",0),"ok":p.get("ok",False),"error":p.get("error",""),"ids":p.get("ids",[])}
