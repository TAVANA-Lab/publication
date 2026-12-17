#!/usr/bin/env python3
"""Publish a staged TAVANA pilot archive to the public research repository.
Defaults to validation only. Never overwrites an existing release or asset.
"""
import argparse, hashlib, json, re, subprocess, tempfile, zipfile
from pathlib import Path
REPO="TAVANA-Lab/research"
def gh(*args):
    return subprocess.run(["gh",*args],check=True,capture_output=True,text=True,encoding="utf-8",timeout=120).stdout
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def verify_zip(p):
    with zipfile.ZipFile(p) as z:
        names=z.namelist()
        if len(names)!=len(set(names)): raise ValueError("duplicate archive path")
        checks={}
        for line in z.read("SHA256SUMS").decode("utf-8").splitlines():
            digest,name=line.split("  ",1)
            if not re.fullmatch("[0-9a-f]{64}",digest) or name in checks: raise ValueError("invalid checksum list")
            checks[name]=digest
        if set(checks)|{"SHA256SUMS"}!=set(names): raise ValueError("unlisted archive entry")
        for name,digest in checks.items():
            if hashlib.sha256(z.read(name)).hexdigest()!=digest: raise ValueError("archive digest mismatch")
        m=json.loads(z.read("manifest.json"))
        if m["status"]!="pilot" or m["evidence"] not in ("E1","E2","E3"): raise ValueError("pilot releases only")
        if not re.fullmatch(r"TR-\d{3,}",m["id"]) or not re.fullmatch(r"\d+\.\d+(?:\.\d+)?",m["version"]): raise ValueError("invalid release ID")
        if not re.fullmatch(r"[0-9a-f]{40}",m["source_revision"]) or not m["url"].startswith("https://huggingface.co/datasets/TAVANA-Lab/") or not m["url"].endswith("/"+m["source_revision"]): raise ValueError("untrusted or unpinned source")
        for a in m["artifacts"]:
            if checks.get(a["path"])!=a["sha256"]: raise ValueError("manifest digest mismatch")
        return m
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("archive",type=Path);p.add_argument("--target",required=True);p.add_argument("--apply",action="store_true");a=p.parse_args()
    archive=a.archive.resolve();m=verify_zip(archive);digest=sha(archive);sidecar=archive.with_name(archive.name+".sha256")
    if sidecar.read_text(encoding="ascii").strip()!=digest+"  "+archive.name: raise ValueError("sidecar mismatch")
    if not re.fullmatch("[0-9a-f]{40}",a.target) or gh("api","repos/"+REPO+"/commits/"+a.target,"--jq",".sha").strip()!=a.target: raise ValueError("invalid GitHub target")
    tag=m["id"].lower()+"-v"+m["version"]
    releases=json.loads(gh("api","repos/"+REPO+"/releases?per_page=100","--paginate","--slurp"))
    existing=[r for page in releases for r in page if r["tag_name"]==tag]
    if existing: raise ValueError("release already exists; verify separately, no overwrite")
    print(json.dumps({"status":"READY","tag":tag,"sha256":digest,"target":a.target,"apply":a.apply}))
    if not a.apply:return
    raise SystemExit('Legacy public write path retired; submit through scientific-gated release_pipeline.py')
    note="Exploratory pilot ("+m["evidence"]+"), not peer-reviewed or independently replicated. Exact previously public evidence bundle. Original source: "+m["url"]+"\n\nNo additional reuse license is granted. See reports, manifest and checksums.\n\nمطالعه مقدماتی؛ بدون داوری همتا و تکرار مستقل. مجوز بازاستفاده اضافی اعطا نشده است."
    with tempfile.TemporaryDirectory() as d:
        notes=Path(d)/"notes.md";notes.write_text(note,encoding="utf-8")
        gh("release","create",tag,str(archive),str(sidecar),"--repo",REPO,"--target",a.target,"--draft","--prerelease","--title",m["id"]+" v"+m["version"]+" — research pilot","--notes-file",str(notes))
        def check_assets():
            r=json.loads(gh("release","view",tag,"--repo",REPO,"--json","assets,isDraft,isPrerelease,url,tagName"))
            assets={x["name"]:x for x in r["assets"]}
            for p in (archive,sidecar):
                item=assets[p.name]
                if item["size"]!=p.stat().st_size: raise ValueError("remote size mismatch")
            return r
        check_assets()
        gh("release","edit",tag,"--repo",REPO,"--draft=false","--prerelease")
        r=check_assets()
        if r["isDraft"] or not r["isPrerelease"]: raise ValueError("release status mismatch")
        dest=Path(d)/"download";dest.mkdir()
        gh("release","download",tag,"--repo",REPO,"--pattern",archive.name,"--dir",str(dest))
        if sha(dest/archive.name)!=digest: raise ValueError("download digest mismatch")
        actual=gh("api","repos/"+REPO+"/commits/"+tag,"--jq",".sha").strip()
        if actual!=a.target: raise ValueError("release target mismatch")
        print(json.dumps({"status":"PUBLISHED_VERIFIED","url":r["url"],"tag":tag,"sha256":digest,"target":actual}))
if __name__=="__main__":main()
