#!/usr/bin/env python3
"""TAVANA-PUB-001: deterministic offline release staging (no network writes)."""
import argparse
import datetime
import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse

SECRET = re.compile(rb"(?i)(?:hf_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-(?:proj-)?[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|AKIA[0-9A-Z]{16})")
TEXT_SUFFIXES = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".py", ".cff", ".toml", ".html", ".css", ".sh", ".ps1", ".xml"}
RESERVED = {"manifest.json", "SHA256SUMS", "CITATION.cff"}

def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()

def check(cond, msg):
    if not cond:
        raise ValueError(msg)

def string(x):
    return isinstance(x, str) and bool(x.strip()) and "REPLACE" not in x

def prepare(src, out, *, canonical_lf=False):
    src, out = Path(src).resolve(), Path(out).resolve()
    check(src.is_dir() and not out.exists() and src not in out.parents and out not in src.parents, "isolated input and new output required")
    mp = src / "manifest.json"
    check(mp.is_file() and not mp.is_symlink(), "manifest.json required")
    raw = mp.read_bytes()
    check(not SECRET.search(raw), "possible credential in manifest")
    m = json.loads(raw)
    check(m.get("schema_version") == 1, "unsupported schema")
    check(re.fullmatch(r"TR-\d{3,}", m.get("id","")), "invalid research ID")
    check(re.fullmatch(r"\d+\.\d+(?:\.\d+)?", m.get("version","")), "invalid version")
    check(m.get("status") in {"pilot","technical-report","validated"}, "invalid status")
    check(m.get("evidence") in {"E0","E1","E2","E3"}, "invalid evidence")
    check(m["status"] != "validated" or m["evidence"] == "E3", "validated requires declared E3")
    for k in ("title_en","title_fa","limitations_en","limitations_fa","source_revision","license_status"):
        check(string(m.get(k)), "missing or placeholder: "+k)
    check(re.search(r"[\u0600-\u06ff]", m["title_fa"]), "Persian title required")
    datetime.date.fromisoformat(m["date"])
    u = urlparse(m["url"])
    check(u.scheme == "https" and u.netloc and string(m["url"]) and not u.username and not u.password and not u.query and not u.fragment, "invalid public URL")
    authors = m.get("authors")
    check(isinstance(authors,list) and authors and all(isinstance(a,dict) and string(a.get("name")) for a in authors), "author names required")
    items = m.get("artifacts")
    check(isinstance(items,list) and items, "artifact manifest required")
    declared = {}
    for a in items:
        p = a["path"]
        q = PurePosixPath(p)
        check(p and not q.is_absolute() and "\\" not in p and p == q.as_posix() and ".." not in q.parts and not any(x.startswith(".") for x in q.parts) and ":" not in p and p not in RESERVED, "unsafe/reserved path")
        check(p not in declared, "duplicate path")
        f = src / p
        check(f.is_file() and not any(t.is_symlink() for t in [f,*f.parents] if t != src and src in t.parents), "missing or symlink artifact: "+p)
        check(re.fullmatch(r"[0-9a-f]{64}", a.get("sha256","")) and sha(f)==a["sha256"], "checksum mismatch: "+p)
        if f.suffix.lower() in TEXT_SUFFIXES:
            with f.open("rb") as stream:
                previous = b""
                for block in iter(lambda: stream.read(1024*1024), b""):
                    check(not SECRET.search(previous+block), "possible credential: "+p)
                    previous = block[-4096:]
        declared[p] = f
    check({"report-fa.md","report-en.md"} <= declared.keys(), "both full reports required")
    check(all(declared[p].stat().st_size > 0 for p in ("report-fa.md","report-en.md")), "empty report")
    check(re.search(r"[\u0600-\u06ff]", declared["report-fa.md"].read_text(encoding="utf-8")), "Persian report missing Persian text")
    actual = set()
    for f in src.rglob("*"):
        check(not f.is_symlink(), "symlink forbidden")
        if f.is_file(): actual.add(f.relative_to(src).as_posix())
    check(actual == set(declared)|{"manifest.json"}, "unlisted input files")
    out.parent.mkdir(parents=True,exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".tavana-stage-", dir=out.parent))
    try:
        for p,f in sorted(declared.items()):
            dest=temp/p
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dest)
            check(sha(dest)==next(a["sha256"] for a in items if a["path"]==p), "artifact changed during build")
        (temp/"manifest.json").write_text(json.dumps(m,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8",newline="\n" if canonical_lf else None)
        # JSON string scalars are valid YAML 1.2; author names can be organization names.
        j=lambda x:json.dumps(x,ensure_ascii=False)
        check(m.get("citation_type","dataset") in {"dataset","software"},"invalid citation type")
        cff=["cff-version: 1.2.0","message: "+j("Please cite this research artifact."),"title: "+j(m["title_en"]),"type: "+m.get("citation_type","dataset"),"version: "+j(m["version"]),"date-released: "+j(m["date"]),"url: "+j(m["url"]),"authors:"]
        for a in authors:
            cff.append("  - name: "+j(a["name"]))
        (temp/"CITATION.cff").write_text("\n".join(cff)+"\n",encoding="utf-8",newline="\n" if canonical_lf else None)
        hashes=[sha(f)+"  "+f.relative_to(temp).as_posix() for f in sorted(temp.rglob("*")) if f.is_file()]
        (temp/"SHA256SUMS").write_text("\n".join(hashes)+"\n",encoding="utf-8",newline="\n" if canonical_lf else None)
        check(not out.exists(), "output appeared during build")
        temp.rename(out)
        return {"status":"STAGED_NOT_PUBLISHED","id":m["id"],"version":m["version"],"files":len(hashes)+1,"manifest_sha256":sha(out/"manifest.json")}
    finally:
        if temp.exists(): shutil.rmtree(temp)

def self_test():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); src=root/"input"; src.mkdir()
        en=src/"report-en.md"; fa=src/"report-fa.md"
        en.write_text("# Synthetic report\n",encoding="utf-8")
        fa.write_text("# گزارش مصنوعی\n",encoding="utf-8")
        m={"schema_version":1,"id":"TR-999","version":"0.1","status":"pilot","evidence":"E1","title_en":"Synthetic","title_fa":"آزمایشی","date":"2026-12-16","authors":[{"name":"Synthetic Author"}],"url":"https://example.org/synthetic","license_status":"not-granted","limitations_en":"Synthetic only","limitations_fa":"فقط مصنوعی","source_revision":"test","artifacts":[{"path":p.name,"sha256":sha(p)} for p in (en,fa)]}
        def save(): (src/"manifest.json").write_text(json.dumps(m,ensure_ascii=False),encoding="utf-8")
        save(); prepare(src,root/"a"); prepare(src,root/"b")
        check((root/"a"/"SHA256SUMS").read_bytes()==(root/"b"/"SHA256SUMS").read_bytes(),"not deterministic")
        for label, mutate, undo in [
            ("unlisted",lambda:(src/"extra.txt").write_text("extra"),lambda:(src/"extra.txt").unlink()),
            ("checksum",lambda:en.write_text("changed"),lambda:en.write_text("# Synthetic report\n")),
            ("path traversal",lambda:m["artifacts"].append({"path":"../outside","sha256":"0"*64}),lambda:m["artifacts"].pop()),
            ("evidence",lambda:m.update(status="validated"),lambda:m.update(status="pilot")),
            ("missing language",lambda:m.update(title_fa="English"),lambda:m.update(title_fa="آزمایشی")),
            ("credential",lambda:(en.write_text("hf_"+"A"*30),m["artifacts"][0].update(sha256=sha(en))),lambda:(en.write_text("# Synthetic report\n"),m["artifacts"][0].update(sha256=sha(en)))),
        ]:
            mutate();save()
            try: prepare(src,root/("fail-"+label))
            except ValueError: pass
            else: raise AssertionError("negative test accepted: "+label)
            undo();save()
        print(json.dumps({"status":"PASS","deterministic":True,"negative_tests":6,"scope":"synthetic offline staging only"}))

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input",nargs="?");ap.add_argument("output",nargs="?");ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args()
    try:
        if args.self_test: self_test()
        elif args.input and args.output: print(json.dumps(prepare(args.input,args.output),ensure_ascii=False))
        else: ap.error("INPUT OUTPUT or --self-test required")
    except (ValueError, OSError, KeyError, TypeError) as e:
        print("ERROR: "+str(e),file=sys.stderr);sys.exit(2)
