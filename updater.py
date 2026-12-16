"""Download verified project snapshots from the fixed Tenamiyora repository."""
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import urllib.request
import urllib.error
import zipfile
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone

REPO = "https://api.github.com/repos/Aspksa/Tenamiyora"
ARCHIVE = "https://codeload.github.com/Aspksa/Tenamiyora/zip/"
API_PAUSED_UNTIL = 0.0
SHA = re.compile(r"[0-9a-f]{40}\Z")
LIMIT = 32 * 1024 * 1024
TOTAL_LIMIT = 128 * 1024 * 1024
PROTECTED = {".git", ".venv", "runtime", ".runtime", "node_modules", "__pycache__", "data", "backups", "updates", ".env", "secrets.json"}
RESERVED = {"CON", "PRN", "AUX", "NUL", *("COM"+str(i) for i in range(1,10)), *("LPT"+str(i) for i in range(1,10))}

class GitHubHTTPError(ValueError):
    def __init__(self,status,endpoint,detail="",headers=None):
        self.status=status
        self.endpoint=endpoint
        headers=headers or {}
        self.rate_limited=status==429 or (status==403 and ("rate limit" in detail.casefold() or headers.get("X-RateLimit-Remaining")=="0"))
        try:
            self.retry_after=max(60,min(3600,int(headers.get("Retry-After") or (float(headers.get("X-RateLimit-Reset",0))-time.time()) or 300)))
        except (ValueError,TypeError,OverflowError):
            self.retry_after=300
        if not headers.get("Retry-After") and not headers.get("X-RateLimit-Reset"):self.retry_after=300
        super().__init__(f"GitHub HTTP {status} ({endpoint})"+(": "+detail if detail else ""))

def download(url, limit=LIMIT, progress=None):
    req = urllib.request.Request(url, headers={"User-Agent":"Tenamiyora-Updater/2", "Accept":"application/vnd.github+json" if url.startswith(REPO) else "application/zip", "Cache-Control":"no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=45) as res:
            if progress is None:
                data = res.read(limit+1)
            else:
                chunks=[]
                received=0
                try:
                    total=int(res.headers.get("Content-Length",0))
                except ValueError:
                    total=0
                while True:
                    chunk=res.read(65536)
                    if not chunk:
                        break
                    received+=len(chunk)
                    if received>limit:
                        raise ValueError("Превышен допустимый размер загрузки")
                    chunks.append(chunk)
                    progress("Скачивание",received,total)
                data=b"".join(chunks)
    except urllib.error.HTTPError as exc:
        detail=""
        try:
            obj=json.loads(exc.read(4096))
            detail=" ".join(str(obj.get("message","")).split())[:180]
        except (ValueError,TypeError,AttributeError,OSError):
            pass
        raise GitHubHTTPError(exc.code,url.split("?",1)[0].rsplit("/",1)[-1],detail,exc.headers) from exc
    except OSError as exc:
        raise ValueError("GitHub недоступен: "+str(exc)) from exc
    if len(data)>limit:
        raise ValueError("Превышен допустимый размер загрузки")
    return data

def api(path):
    return json.loads(download(REPO+path, 8*1024*1024))

def safe_path(name):
    if not isinstance(name,str) or not name or "\\" in name:
        raise ValueError("Недопустимый путь обновления")
    parts = name.split("/")
    for p in parts:
        if (not p or p in {".",".."} or p.endswith(("."," ")) or
            any(c in p for c in ':*?"<>|') or any(ord(c)<32 for c in p) or
            p.split(".")[0].upper() in RESERVED):
            raise ValueError("Недопустимый путь обновления: "+name)
        if p.casefold() in PROTECTED or p.lower().endswith((".db",".sqlite",".sqlite3",".sqlite-wal",".sqlite-shm",".log",".pyc")) or p.lower().startswith(".env."):
            raise ValueError("Обновление содержит защищённый путь: "+name)
    return Path(*parts)

def destination(root, data, name):
    rel=safe_path(name)
    target=root/rel
    for p in (target,*target.parents):
        if p==root:
            break
        if p.is_symlink() or (hasattr(p,"is_junction") and p.is_junction()):
            raise ValueError("Символьная ссылка в пути: "+name)
    resolved=target.resolve()
    if not resolved.is_relative_to(root.resolve()) or resolved.is_relative_to(data.resolve()):
        raise ValueError("Обновление затрагивает защищённую папку: "+name)
    return target

def blob_sha(content):
    return hashlib.sha1(("blob "+str(len(content))+"\0").encode()+content).hexdigest()

def valid_sha(value):
    return isinstance(value,str) and SHA.fullmatch(value) is not None

def main_commit():
    # Prefer the branch endpoint; fall back to the commits endpoint on validation/not-found errors.
    try:
        branch=api("/branches/main")
        commit=branch["commit"]
        if not valid_sha(commit["sha"]) or not valid_sha(commit["commit"]["tree"]["sha"]):
            raise ValueError("GitHub вернул некорректный коммит ветки")
        return commit
    except GitHubHTTPError as exc:
        if exc.status not in (404,422):
            raise
    return api("/commits/main")

def tree_entries(tree_sha):
    try:
        tree=api("/git/trees/"+tree_sha+"?recursive=1")
        if not tree.get("truncated"):
            return tree["tree"]
    except GitHubHTTPError as exc:
        if exc.status not in (404,422):
            raise
    # Some GitHub gateways reject recursive requests. Traverse immutable tree hashes instead.
    pending=[("",tree_sha,0)]
    result=[]
    calls=0
    while pending:
        prefix,sha,depth=pending.pop()
        calls+=1
        if calls>256 or depth>24 or not valid_sha(sha):
            raise ValueError("Превышен предел обхода дерева GitHub")
        tree=api("/git/trees/"+sha)
        if tree.get("truncated"):
            raise ValueError("Список файлов GitHub неполный")
        for entry in tree["tree"]:
            name=entry["path"]
            if "/" in name:
                raise ValueError("Некорректный путь дерева GitHub")
            path=prefix+name
            safe_path(path)
            if entry["type"]=="tree":
                pending.append((path+"/",entry["sha"],depth+1))
            else:
                result.append(dict(entry,path=path))
            if len(result)>10000 or len(pending)>10000:
                raise ValueError("Слишком много файлов обновления")
    return result

def remote_api():
    commit=main_commit()
    sha=commit["sha"]
    tree_sha=commit["commit"]["tree"]["sha"]
    if not valid_sha(sha) or not valid_sha(tree_sha):
        raise ValueError("GitHub вернул некорректный коммит")
    tree=tree_entries(tree_sha)
    entries={}
    names=set()
    for entry in tree:
        if entry["type"]=="tree":
            continue
        name=entry["path"]
        safe_path(name)
        if entry["type"]!="blob" or entry["mode"] not in ("100644","100755") or not SHA.fullmatch(entry["sha"]):
            raise ValueError("Неподдерживаемый тип файла: "+name)
        if name.casefold() in names:
            raise ValueError("Конфликт имён файлов Windows")
        names.add(name.casefold())
        entries[name]=entry["sha"]
    validate_entries(entries)
    return sha,entries,commit["commit"]["message"].split("\n")[0][:240]

def validate_entries(entries):
    if not {"server.py","updater.py","build.mjs","Tenamiyora.bat","web/app.ts","web/index.html","web/style.css"} <= entries.keys():
        raise ValueError("В обновлении отсутствуют обязательные файлы")
    if "web/app.js" in entries:
        raise ValueError("Сгенерированный JS не должен храниться в Git")
 
def remote_archive():
    # Official public branch ZIP, outside the REST API quota. Git archive embeds the commit ID.
    # This is HTTPS provenance plus archive integrity, not an independently verified Git API tree.
    raw=download(ARCHIVE+"refs/heads/main")
    entries={}
    names=set()
    total=0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        try:
            sha=archive.comment.decode("ascii").strip()
        except UnicodeDecodeError:
            raise ValueError("Архив GitHub не содержит корректный идентификатор коммита") from None
        if not valid_sha(sha):
            raise ValueError("Архив GitHub не содержит корректный идентификатор коммита")
        for info in archive.infolist():
            if info.is_dir():continue
            prefix,sep,name=info.filename.partition("/")
            if not sep or prefix not in ("Tenamiyora-main","Tenamiyora-"+sha):
                raise ValueError("Неожиданный файл в архиве")
            safe_path(name)
            if name.casefold() in names or stat.S_ISLNK(info.external_attr>>16):
                raise ValueError("Недопустимый тип или дубликат файла: "+name)
            mode=stat.S_IFMT(info.external_attr>>16)
            if mode not in (0,stat.S_IFREG):
                raise ValueError("Недопустимый тип файла: "+name)
            names.add(name.casefold())
            total+=info.file_size
            if len(names)>10000 or total>TOTAL_LIMIT or info.file_size>LIMIT:
                raise ValueError("Архив слишком большой")
            entries[name]=blob_sha(archive.read(info))
    validate_entries(entries)
    return sha,entries,"Архив GitHub · без REST API (проверка по HTTPS и содержимому)"

def remote():
    global API_PAUSED_UNTIL
    if time.monotonic()<API_PAUSED_UNTIL:
        return remote_archive()
    try:
        return remote_api()
    except GitHubHTTPError as exc:
        if not exc.rate_limited:raise
        API_PAUSED_UNTIL=time.monotonic()+exc.retry_after
        return remote_archive()

def differences(root,data,entries):
    changed=[]
    for name,digest in entries.items():
        p=destination(root,data,name)
        if not p.is_file() or p.stat().st_size>LIMIT or blob_sha(p.read_bytes())!=digest:
            changed.append(name)
    return changed

def check(root,data):
    sha,entries,message=remote()
    changed=differences(root,data,entries)
    return {"commit":sha,"message":message,"available":bool(changed),"changed":len(changed)}

def prepare(root,data,expected,progress=None):
    sha,entries,_=remote()
    if sha!=expected:
        raise ValueError("Ветка GitHub изменилась. Проверьте обновления снова.")
    if not differences(root,data,entries):
        raise ValueError("Проект уже актуален")
    stage=Path(tempfile.mkdtemp(prefix="tenamiyora-update-"))
    try:
        url=ARCHIVE+sha
        raw=download(url,progress=progress) if progress else download(url)
        if progress:
            progress("Проверка файлов",len(raw),len(raw))
        found=set()
        total=0
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                prefix,name=info.filename.split("/",1)
                if prefix!="Tenamiyora-"+sha or name not in entries or name in found:
                    raise ValueError("Неожиданный файл в архиве")
                if stat.S_ISLNK(info.external_attr>>16):
                    raise ValueError("Архив содержит ссылку")
                total+=info.file_size
                if total>TOTAL_LIMIT or info.file_size>LIMIT:
                    raise ValueError("Архив слишком большой")
                content=archive.read(info)
                if blob_sha(content)!=entries[name]:
                    raise ValueError("Контрольная сумма не совпала: "+name)
                target=stage/safe_path(name)
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(content)
                found.add(name)
        if found!=entries.keys():
            raise ValueError("В архиве отсутствуют файлы")
        if progress:
            progress("Сборка интерфейса")
        for p in stage.rglob("*.py"):
            compile(p.read_bytes(),str(p),"exec")
        node=shutil.which("node")
        if not node:
            raise ValueError("Node.js не найден")
        for cmd in ([node,"build.mjs"],[node,"--check","web/app.js"]):
            subprocess.run(cmd,cwd=stage,check=True,timeout=60,capture_output=True)
        if progress:
            progress("Готово к перезапуску",1,1)
        return stage,sha,sorted(entries)
    except Exception:
        shutil.rmtree(stage,ignore_errors=True)
        raise

def apply(root,data,prepared):
    stage,sha,names=prepared
    names=[*names,"web/app.js"]
    backup=data/"updates"/(datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")+"-"+sha[:8])
    backup.mkdir(parents=True)
    records=[]
    applied=[]
    try:
        for name in names:
            target=destination(root,data,name)
            if target.exists() and not target.is_file():
                raise ValueError("Путь занят папкой: "+name)
            exists=target.exists()
            if exists:
                saved=backup/"files"/safe_path(name)
                saved.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(target,saved)
            records.append((name,exists))
        (backup/"manifest.json").write_text(json.dumps({"commit":sha,"files":records},ensure_ascii=False),encoding="utf-8")
        for name,exists in records:
            target=destination(root,data,name)
            target.parent.mkdir(parents=True,exist_ok=True)
            replace_file(stage/safe_path(name),target)
            applied.append((name,exists))
        return backup
    except Exception:
        for name,exists in reversed(applied):
            target=destination(root,data,name)
            if exists:
                replace_file(backup/"files"/safe_path(name),target)
            else:
                target.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(stage,ignore_errors=True)

def replace_file(source,target):
    fd,tmp=tempfile.mkstemp(prefix=".tenamiyora-",dir=target.parent)
    os.close(fd)
    try:
        shutil.copy2(source,tmp)
        os.replace(tmp,target)
    finally:
        Path(tmp).unlink(missing_ok=True)
