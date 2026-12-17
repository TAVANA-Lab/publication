#!/usr/bin/env python3
"""Submit a reviewed result to the private Git queue; no public publication."""
import argparse,json,os,shutil,subprocess,tempfile
from pathlib import Path
from release_pipeline import PRIVATE,private_repo,build,dump,check
from sync_private_queue import BRANCH,MAX_FILE,MAX_BUNDLE,file_manifest
from scientific_gate import validate_science
from publication_privacy import validate_public_privacy

def git(*args):
    p=subprocess.run(["git",*map(str,args)],capture_output=True,timeout=180)
    if p.returncode:raise RuntimeError("Git submission failed: "+str(args[0]))
    return p.stdout.decode("utf-8").strip()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate",type=Path);parser.add_argument("--project-repo",type=Path,required=True)
    parser.add_argument("--work-intent",type=Path,required=True);parser.add_argument("--apply",action="store_true")
    a=parser.parse_args();project=a.project_repo.resolve();src=a.candidate.resolve()
    # Canonical project gate is not bypassed by a separate private queue.
    cp=subprocess.run([os.sys.executable,str(project/"scripts/governance/tavana_preflight_v2.py"),"--work-intent",str(a.work_intent.resolve())],cwd=project,capture_output=True,encoding="utf-8")
    check(cp.returncode in (0,5),"project preflight blocked")
    intent=json.loads(a.work_intent.read_text(encoding="utf-8"))
    check(intent.get("workstream")=="release" and intent.get("operation")=="prepare","publication prepare intent required")
    check(cp.returncode==0,"conditional preflight requires separate review")
    commit=git("-C",project,"rev-parse","HEAD")
    check(not git("-C",project,"status","--porcelain"),"clean canonical project required")
    private_repo()
    expected=f"https://github.com/{PRIVATE}.git"
    check(git("-C",project,"remote","get-url","origin") in (expected,expected[:-4],f"git@github.com:{PRIVATE}.git"),"project remote mismatch")
    git("-C",project,"fetch","--no-tags","origin","main")
    git("-C",project,"merge-base","--is-ancestor",commit,"origin/main")
    with tempfile.TemporaryDirectory() as t:
        temp=Path(t);snapshot=temp/"candidate";snapshot.mkdir()
        check(not any(p.is_symlink() for p in src.rglob("*")),"symlink in submission")
        shutil.copytree(src/"input",snapshot/"input")
        shutil.copyfile(src/"card-spec.json",snapshot/"card-spec.json")
        (snapshot/"review-source.json").write_bytes(dump({"project_commit":commit}).encode("utf-8"))
        (snapshot/"READY").write_bytes(b"READY\n")
        total=sum(f.stat().st_size for f in snapshot.rglob("*") if f.is_file())
        check(total<=MAX_BUNDLE and all(f.stat().st_size<=MAX_FILE for f in snapshot.rglob("*") if f.is_file()),"Git queue size exceeded; use trusted external artifact staging")
        dest=temp/"validation";dest.mkdir()
        m,spec,bundle,card,identity,h=build(snapshot,dest)
        validate_science(m,bundle)
        validate_public_privacy(bundle,spec,card)
        name=m["id"]+"-v"+m["version"]
        print(dump({"status":"READY_TO_SUBMIT","candidate":name,"approval_sha256":h,"project_commit":commit}))
        if not a.apply:return
        clone=temp/"queue"
        git("clone","--config","core.autocrlf=false","--single-branch","--branch",BRANCH,expected,clone)
        target=clone/"publication/inbox"/name;target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():
            check(file_manifest(target)==file_manifest(snapshot),"queue version immutable; choose a new version")
            print("ALREADY_SUBMITTED");return
        shutil.copytree(snapshot,target)
        git("-C",clone,"add","--",target.relative_to(clone))
        git("-C",clone,"commit","-m","Queue private research "+name)
        rev=git("-C",clone,"rev-parse","HEAD")
        git("-C",clone,"push","origin",BRANCH)
        actual=git("-C",clone,"ls-remote","origin","refs/heads/"+BRANCH).split()[0]
        check(actual==rev,"private queue remote readback mismatch")
        print(dump({"status":"SUBMITTED_PRIVATE","candidate":name,"queue_commit":rev,"approval_sha256":h}))
if __name__=="__main__":main()
