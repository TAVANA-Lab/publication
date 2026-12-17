#!/usr/bin/env python3
"""Private queue runner. Dry-run unless --enqueue or --publish-approved is supplied."""
import argparse,json,os,re,subprocess,sys,tempfile,hashlib,time,shutil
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

def retry_io(fn):
    for attempt in range(4):
        try:return fn()
        except PermissionError:
            if attempt==3:raise
            time.sleep(0.15*(2**attempt))

def save(path,obj):
    fd,tmp=tempfile.mkstemp(prefix=".receipt-",suffix=".tmp",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:f.write(dump(obj))
        retry_io(lambda:os.replace(tmp,path))
    finally:
        if os.path.exists(tmp):retry_io(lambda:os.unlink(tmp))

def fingerprint(candidate):
    from prepare_release import sha,check
    rows={}
    for f in sorted(candidate.rglob("*")):
        check(not f.is_symlink(),"candidate symlink")
        if f.is_file():rows[f.relative_to(candidate).as_posix()]=retry_io(lambda:sha(f))
    return hashlib.sha256(dump(rows).encode("utf-8")).hexdigest()

def completed_receipt(state,candidate,fp):
    # Never infer completion from the directory name alone. Only a receipt
    # previously bound to the complete immutable input can skip restaging.
    found=[]
    for path in state.glob(candidate.name+"-*.json"):
        d=json.loads(retry_io(lambda:path.read_bytes()))
        h=d.get("approval_sha256","")
        if d.get("status")=="PUBLISHED_VERIFIED" and re.fullmatch(r"[a-f0-9]{64}",h) and path.name==candidate.name+"-"+h+".json" and candidate.name==d.get("id","")+"-v"+d.get("version","") and d.get("candidate_fingerprint")==fp:
            found.append(path)
    if len(found)>1:raise ValueError("ambiguous completed receipt")
    return found[0] if found else None

def resolve_old_error(state,candidate):
    path=state/(candidate.name+"-error.json")
    if path.exists():
        old=json.loads(retry_io(lambda:path.read_bytes()))
        if old.get("status")=="ERROR":
            save(path,{"status":"RESOLVED","previous_error":old,"resolution":"candidate successfully verified; historical cause unknown"})

def safe_error(e,phase):
    return {"status":"ERROR","error_type":type(e).__name__,"phase":phase,
            "errno":getattr(e,"errno",None),"winerror":getattr(e,"winerror",None)}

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
        errors=0;completed_skipped=0;completed_backfilled=0
        work=state/"work";work.mkdir(exist_ok=True)
        for c in sorted(q.iterdir()):
            if not c.is_dir() or c.is_symlink() or c.name.startswith(".") or not (c/"READY").is_file():continue
            if (c/"READY").is_symlink():continue
            phase="fingerprint"
            try:
                fp=fingerprint(c)
                if completed_receipt(state,c,fp):
                    resolve_old_error(state,c);completed_skipped+=1;continue
                phase="build"
                with tempfile.TemporaryDirectory(dir=work) as d:
                    m,spec,bundle,card,identity,h=build(c,Path(d))
                    if fingerprint(c)!=fp:raise ValueError("candidate changed during build")
                    phase="receipt"
                    if c.name!=m["id"]+"-v"+m["version"]:raise ValueError("candidate folder identity mismatch")
                    receipt=state/(c.name+"-"+h+".json")
                    if receipt.exists():
                        r=json.loads(receipt.read_text(encoding="utf-8"))
                        if r.get("status")=="PUBLISHED_VERIFIED":
                            if r.get("approval_sha256")!=h:raise ValueError("published receipt digest mismatch")
                            r["candidate_fingerprint"]=fp;save(receipt,r);resolve_old_error(state,c);completed_backfilled+=1;continue
                    else:r={"id":m["id"],"version":m["version"],"approval_sha256":h,"status":"READY_FOR_REVIEW"}
                    phase="scientific_gate"
                    try:validate_science(m,bundle)
                    except (ValueError,KeyError,TypeError,OSError) as exc:
                        r["status"]="BLOCKED_SCIENTIFIC_GATE";r["scientific_error"]=str(exc);save(receipt,r);continue
                    phase="privacy_gate"
                    try:validate_public_privacy(bundle,spec,card)
                    except (ValueError,KeyError,TypeError,OSError) as exc:
                        r['status']='BLOCKED_PUBLIC_PRIVACY';r['privacy_error']=str(exc);save(receipt,r);continue
                    if not (a.enqueue or a.publish_approved):
                        print(dump(r));continue
                    phase="owner_decision"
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
                    phase="publication"
                    proc=subprocess.run([sys.executable,str(Path(__file__).with_name("release_pipeline.py")),str(c),"--issue",str(issue),"--apply"],capture_output=True,encoding="utf-8",timeout=3600)
                    if proc.returncode:
                        r["status"]="PARTIAL_OR_FAILED_RETRY_SAFE";r["exit_code"]=proc.returncode;save(receipt,r);errors+=1;continue
                    # The final JSON record begins at the final line containing a top-level '{'.
                    last=proc.stdout.rfind("\n{")
                    result=json.loads(proc.stdout[last+1:] if last>=0 else proc.stdout)
                    if result.get("status")!="PUBLISHED_VERIFIED" or result.get("approval_sha256")!=h:raise ValueError("invalid publication receipt")
                    phase="final_receipt"
                    r.update(result);r["candidate_fingerprint"]=fp;save(receipt,r);resolve_old_error(state,c)
            except Exception as e:
                # Do not log private contents or service credentials.
                errors+=1
                info=safe_error(e,phase)
                print(c.name+": "+json.dumps(info),file=sys.stderr)
                save(state/(c.name+"-error.json"),info)
        print("WORKER_SUMMARY",json.dumps({"completed_skipped":completed_skipped,"completed_backfilled":completed_backfilled,"errors":errors}))
        return 1 if errors else 0
if __name__=="__main__":sys.exit(main())
