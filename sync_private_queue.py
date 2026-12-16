#!/usr/bin/env python3
"""Mirror only explicit immutable private queue handoffs; no code execution from source."""
import hashlib,os,re,shutil,subprocess,tempfile
from pathlib import Path,PurePosixPath
from release_pipeline import PRIVATE,private_repo,check
BRANCH="publication-queue"
PREFIX="publication/inbox/"
MAX_FILE=25*1024*1024
MAX_BUNDLE=200*1024*1024

def git(repo,*args):
    p=subprocess.run(["git","-C",str(repo),*args],capture_output=True,timeout=180)
    if p.returncode:raise RuntimeError("private queue git operation failed: "+args[0])
    return p.stdout

def file_manifest(root):
    return {f.relative_to(root).as_posix():hashlib.sha256(f.read_bytes()).hexdigest() for f in root.rglob("*") if f.is_file()}

def sync(source,queue):
    source,queue=Path(source).resolve(),Path(queue).resolve()
    private_repo()
    remote=git(source,"remote","get-url","origin").decode().strip()
    check(remote in (f"https://github.com/{PRIVATE}.git",f"https://github.com/{PRIVATE}",f"git@github.com:{PRIVATE}.git"),"unexpected private queue remote")
    ref=f"refs/remotes/origin/{BRANCH}"
    git(source,"fetch","--no-tags","origin",f"refs/heads/{BRANCH}:{ref}")
    revision=git(source,"rev-parse",ref).decode().strip()
    raw=git(source,"ls-tree","-r","-z",revision,"--",PREFIX)
    groups={}
    for row in raw.split(b"\0"):
        if not row:continue
        info,path=row.split(b"\t",1);mode,kind,oid=info.decode().split();path=path.decode("utf-8")
        check(path.startswith(PREFIX),"unexpected tree path")
        rest=path[len(PREFIX):];parts=PurePosixPath(rest).parts
        if len(parts)<2 or not re.fullmatch(r"TR-\d{3,}-v\d+\.\d+(?:\.\d+)?",parts[0]):continue
        check(mode in ("100644","100755") and kind=="blob" and not any(p.startswith(".") or ":" in p or "\\" in p for p in parts),"unsafe private queue tree")
        rel="/".join(parts[1:])
        check(rel in ("READY","card-spec.json","review-source.json") or rel.startswith("input/"),"unexpected candidate root file")
        groups.setdefault(parts[0],[]).append((rel,oid))
    imported=0
    for name,rows in sorted(groups.items()):
        if "READY" not in {r[0] for r in rows}:continue
        sizes=[int(git(source,"cat-file","-s",oid)) for _,oid in rows]
        check(all(s<=MAX_FILE for s in sizes) and sum(sizes)<=MAX_BUNDLE,"private Git handoff exceeds bounded size")
        with tempfile.TemporaryDirectory(prefix=".import-",dir=queue) as t:
            stage=Path(t)/name;stage.mkdir()
            for rel,oid in rows:
                dst=stage/rel;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_bytes(git(source,"cat-file","blob",oid))
            check((stage/"READY").read_text(encoding="utf-8").strip()=="READY","invalid ready marker")
            dest=queue/name
            if dest.exists():
                check(not dest.is_symlink() and not any(f.is_symlink() for f in dest.rglob("*")) and file_manifest(stage)==file_manifest(dest),"immutable queue conflict; use new release version")
            else:
                stage.rename(dest);imported+=1
    print("PRIVATE_QUEUE_SYNC",revision,"imported",imported)
    return imported
