"""Cloud.ru model metadata, with a dated public documentation fallback."""
import re
import json
from datetime import date

SOURCE="https://cloud.ru/docs/foundation-models/ug/topics/overview__available__models"
TARIFFS="https://cloud.ru/products/evolution-ai-factory/catalog-foundation-models"
VERIFIED="2026-12-16"
# Exact model IDs only. These are documentation facts, not live pricing.
KNOWN={
 "GigaChat/GigaChat-4-37B-A3":("llm",262144,"Sber","reasoning,tools,json"),
 "GigaChat/GigaChat-4-708B-A41":("llm",1000000,"Sber","tools,json"),
 "ai-sage/GigaChat3.5-432B-A28B":("llm",262144,"Sber","tools,json"),
 "GigaChat/GigaChat-3-Pro":("llm",262144,"Sber","tools,json"),
 "ai-sage/GigaChat3-10B-A1.8B":("llm",262144,"Sber","tools,json"),
 "GigaChat/GigaASR":("stt",None,"Sber","audio"),
 "GigaChat/SaluteSpeech":("tts",None,"Sber",""),
 "ai-sage/Giga-Embeddings-instruct-3B":("embedding",8192,"Sber",""),
 "ai-sage/Giga-Embeddings-instruct-480M":("embedding",8192,"Sber",""),
 "hivetrace/HiveTraceGuard-Pro":("guard",40960,"HiveTrace","tools,json"),
 "MiniMaxAI/MiniMax-M3":("llm",524288,"MiniMax","reasoning,tools,json,vision"),
 "openai/gpt-oss-120b":("llm",131072,"OpenAI","reasoning,tools,json"),
 "Qwen/Qwen3.5-397B-A17B":("llm",262144,"Alibaba Cloud","reasoning,tools,json,vision"),
 "Qwen/Qwen3.6-35B-A3B":("llm",262144,"Alibaba Cloud","reasoning,tools,json,vision"),
 "Qwen/Qwen3-Coder-Next":("llm",262144,"Alibaba Cloud","tools,json"),
 "Qwen/Qwen3-Embedding-0.6B":("embedding",32768,"Alibaba Cloud",""),
 "Qwen/Qwen3-VL-Embedding-2B":("embedding",32768,"Alibaba Cloud","vision,video"),
 "Qwen/Qwen3-VL-Embedding-8B":("embedding",32768,"Alibaba Cloud","vision,video"),
 "BAAI/bge-m3":("embedding",8192,"BAAI",""),
 "Qwen/Qwen3-Reranker-0.6B":("rerank",40960,"Alibaba Cloud",""),
 "Qwen/Qwen3-VL-Reranker-2B":("rerank",32768,"Alibaba Cloud","vision,video"),
 "Qwen/Qwen3-VL-Reranker-8B":("rerank",32768,"Alibaba Cloud","vision,video"),
 "BAAI/bge-reranker-v2-m3":("rerank",8192,"BAAI",""),
 "deepseek-ai/DeepSeek-OCR-2":("ocr",8192,"DeepSeek","vision"),
 "openai/whisper-large-v3":("stt",448,"OpenAI","audio")
}
TYPES={"llm":"llm","chat":"llm","chat_completion":"llm","chat_completions":"llm","text_generation":"llm","embedding":"embedding","embeddings":"embedding","rerank":"rerank","reranker":"rerank","stt":"stt","asr":"stt","speech_to_text":"stt","transcription":"stt","tts":"tts","text_to_speech":"tts","ocr":"ocr","guard":"guard","image_generation":"image","video_generation":"video"}
FEATURES={"reasoning":"reasoning","function_calling":"tools","tool_calling":"tools","tools":"tools","structured_output":"json","structure_output":"json","vision":"vision","image_input":"vision","audio_in":"audio","audio_input":"audio","video_in":"video","video_input":"video","web_search":"web","image_gen":"image","image_generation":"image"}

def norm(value):
    return re.sub(r"[\s-]+","_",str(value).strip().lower())

def describe(row):
    mid=row["id"]
    meta=row.get("metadata")
    meta=meta if isinstance(meta,dict) else {}
    known=KNOWN.get(mid)
    role="unknown"
    origin="unknown"
    for obj in (meta,row):
        for field in ("type","task","model_type"):
            val=TYPES.get(norm(obj.get(field,"")))
            if val:
                role,origin=val,"api"
                break
        if origin=="api":
            break
    if role=="unknown" and known:
        role,origin=known[0],"docs"
    if role=="unknown":
        name=mid.lower()
        for pattern,value in ((r"rerank","rerank"),(r"embed|(?:^|[/_-])bge[-_]|(?:^|[/_-])e5[-_]","embedding"),(r"whisper|gigaasr|(?:^|[/_-])asr(?:$|[-_/])","stt"),(r"salutespeech|(?:^|[/_-])tts(?:$|[-_/])","tts"),(r"ocr","ocr"),(r"guard","guard")):
            if re.search(pattern,name):
                role,origin=value,"name"
                break
    caps=set(known[3].split(","))-{""} if known else set()
    for obj in (meta,row):
        for field in ("features","capabilities","supported_tasks"):
            values=obj.get(field,[])
            if isinstance(values,dict):
                values=[k for k,v in values.items() if v is True]
            elif isinstance(values,str):
                values=[v.strip() for v in values.split(",")]
            if isinstance(values,list):
                caps.update(FEATURES[norm(v)] for v in values if isinstance(v,str) and norm(v) in FEATURES)
    ctx=None
    for obj in (meta,row):
        for field in ("context_length","max_context_length","max_context_tokens","context_window"):
            val=obj.get(field)
            if type(val) is int and val>0:
                ctx=val
                break
        if ctx:
            break
    provider=meta.get("provider",row.get("provider",""))
    provider=provider if isinstance(provider,str) else ""
    free_preview=mid=="GigaChat/GigaChat-4-708B-A41"
    # Never infer zero price from a name, missing prices or a zero output price.
    return {"id":mid,"role":role,"role_source":origin,"features":sorted(caps),"context":ctx or (known[1] if known else None),"developer":known[2] if known else "","provider":provider[:100],"docs_date":VERIFIED if known else "","free_preview":free_preview,"free_snapshot_current":free_preview and 0<=(date.today()-date.fromisoformat(VERIFIED)).days<=7}

def catalog(rows):
    by_id={}
    for row in rows:
        if isinstance(row,dict) and isinstance(row.get("id"),str) and 0<len(row["id"])<=512:
            by_id[row["id"]]=describe(row)
    return [by_id[k] for k in sorted(by_id)]

def roles(cards):
    # Unknown models remain selectable as unverified chat candidates for compatibility.
    return ([x["id"] for x in cards if x["role"] in ("llm","unknown")],
            [x["id"] for x in cards if x["role"]=="embedding" and not ("vision" in x["features"] or "vl-embedding" in x["id"].lower())])
