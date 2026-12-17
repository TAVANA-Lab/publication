#!/usr/bin/env python3
"""Private queue runner. Dry-run unless --enqueue or --publish-approved is supplied."""
import argparse,json,os,re,subprocess,sys,tempfile
from pathlib import Path
from release_pipeline import build,enqueue,verify_approval,dump,get_token,ensure_reaction_request
from scientific_gate import validate_science
from publication_privacy import validate_public_privacy

def lock(file):
    if os.name=="nt":
        import msvcrt
        file.seek(0);msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
    else:
        import fcntl
        fcntl.flock(file,fcntl.LOCK_EX|fcntl.LOCK_NB)

def save(path,obj):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(dump(obj),encoding="utf-8")
    os.replace(tmp,path)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queue",type=Path)
    parser.add_argument("--source-repo",type=Path)
    parser.add_argument("--enqueue",action="store_true")
    parser.add_argument("--publish-approved",action="store_true")
    a=parser.parse_args();q=a.queue.resolve()
    q.mkdir(parents=True,exist_ok=True);state=q/".state";state.mkdir(exist_ok=True)
    with (state/"worker.lock").open("a+b") as f:
        try:lock(f)
        except OSError:print("QUEUE_WORKER_BUSY");return
        if a.source_repo:
            from sync_private_queue import sync
            sync(a.source_repo,q)
        for c in sorted(q.iterdir()):
            if not c.is_dir() or c.is_symlink() or c.name.startswith(".") or not (c/"READY").is_file():continue
            if (c/"READY").is_symlink():continue
            try:
                with tempfile.TemporaryDirectory() as d:
                    m,spec,bundle,card,identity,h=build(c,Path(d))
                    if c.name!=m["id"]+"-v"+m["version"]:raise ValueError("candidate folder identity mismatch")
                    receipt=state/(c.name+"-"+h+".json")
                    if receipt.exists():
                        r=json.loads(receipt.read_text(encoding="utf-8"))
                        if r.get("status")=="PUBLISHED_VERIFIED":continue
                    else:r={"id":m["id"],"version":m["version"],"approval_sha256":h,"status":"READY_FOR_REVIEW"}
                    try:validate_science(m,bundle)
                    except (ValueError,KeyError,TypeError,OSError) as exc:
                        r["status"]="BLOCKED_SCIENTIFIC_GATE";r["scientific_error"]=str(exc);save(receipt,r);continue
                    try:validate_public_privacy(bundle,spec,card)
                    except (ValueError,KeyError,TypeError,OSError) as exc:
                        r['status']='BLOCKED_PUBLIC_PRIVACY';r['privacy_error']=str(exc);save(receipt,r);continue
                    if not (a.enqueue or a.publish_approved):
                        print(dump(r));continue
                    if not r.get("issue_url"):
                        r["issue_url"]=enqueue(m,spec,h,c,bundle);r["status"]="AWAITING_OWNER_APPROVAL";save(receipt,r)
                    issue=int(r["issue_url"].rstrip("/").split("/")[-1])
                    try:approval=verify_approval(m,h,issue)
                    except ValueError:
                        r["status"]="AWAITING_OWNER_APPROVAL";save(receipt,r)
                        r["approval_request_url"]=ensure_reaction_request(m,h,issue);save(receipt,r);continue
                    r["status"]="OWNER_APPROVED";r["approval"]=approval;save(receipt,r)
                    if not a.publish_approved:continue
                    if not get_token():
                        r["status"]="BLOCKED_HF_CREDENTIAL";save(receipt,r);continue
                    # Recompute and recheck all approval-bound bytes inside the release process.
                    proc=subprocess.run([sys.executable,str(Path(__file__).with_name("release_pipeline.py")),str(c),"--issue",str(issue),"--apply"],capture_output=True,encoding="utf-8",timeout=3600)
                    if proc.returncode:
                        r["status"]="PARTIAL_OR_FAILED_RETRY_SAFE";r["exit_code"]=proc.returncode;save(receipt,r);continue
                    # The final JSON record begins at the final line containing a top-level '{'.
                    last=proc.stdout.rfind("\n{")
                    result=json.loads(proc.stdout[last+1:] if last>=0 else proc.stdout)
                    if result.get("status")!="PUBLISHED_VERIFIED" or result.get("approval_sha256")!=h:raise ValueError("invalid publication receipt")
                    r.update(result);save(receipt,r)
            except Exception as e:
                # Do not log private contents or service credentials.
                print(c.name+": "+type(e).__name__,file=sys.stderr)
                save(state/(c.name+"-error.json"),{"status":"ERROR","error_type":type(e).__name__})
if __name__=="__main__":main()
