"""Download a private GitHub release without Git or Python on the target PC."""
import json, os, shutil, tempfile, urllib.request, zipfile
from pathlib import Path
from portable_update import prepare, verify

API="https://api.github.com/repos/dagxam/MyAI"
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not newurl.startswith("https://"):
            raise ValueError("Unsafe download redirect")
        result=super().redirect_request(req,fp,code,msg,headers,newurl)
        if result is not None:
            result.remove_header("Authorization")
        return result

def download(target,token):
    opener=urllib.request.build_opener(Redirect())
    def request(url,accept):
        req=urllib.request.Request(url,headers={"Accept":accept,"User-Agent":"MyAI-Updater","X-GitHub-Api-Version":"2022-11-28"})
        if token:req.add_unredirected_header("Authorization","Bearer "+token)
        return opener.open(req,timeout=120)
    with request(API+"/releases/latest","application/vnd.github+json") as response:
        release=json.load(response)
    asset=next((a for a in release["assets"] if a["name"]=="MyAI-Windows.zip"),None)
    if not asset:raise RuntimeError("No Windows release available.")
    if not isinstance(asset["id"],int):raise ValueError("Invalid asset")
    with tempfile.TemporaryDirectory(prefix=".github-release-",dir=target) as tmp:
        tmp=Path(tmp); archive=tmp/"release.zip"
        with request(API+"/releases/assets/"+str(asset["id"]),"application/octet-stream") as response, archive.open("wb") as out:
            shutil.copyfileobj(response,out)
        import hashlib
        digest=asset.get("digest")
        if digest:
            with archive.open("rb") as f: actual=hashlib.file_digest(f,"sha256").hexdigest()
            if digest!="sha256:"+actual:raise ValueError("Release checksum mismatch")
        source=tmp/"source";source.mkdir()
        with zipfile.ZipFile(archive) as z:
            for entry in z.infolist():
                p=Path(entry.filename)
                if p.is_absolute() or ".." in p.parts or ":" in entry.filename or "\\" in entry.filename:
                    raise ValueError("Unsafe archive path")
                if not p.parts or not (p.parts[0] in {"MyAI.exe","MyAI-build.json"} or p.parts[0].startswith("runtime_")):
                    raise ValueError("Unexpected release file")
            z.extractall(source)
        verify(source)
        return prepare(source,target)
