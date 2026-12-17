#!/usr/bin/env python3
"""TAVANA-PUB-001: private queue, owner approval, immutable multi-platform release."""
import argparse, base64, hashlib, json, os, re, subprocess, tempfile, zipfile
from pathlib import Path
from prepare_release import prepare, sha, check, SECRET
from scientific_gate import validate_science
from publication_privacy import validate_public_privacy
from stage_hf import inspect_bundle
from sync_catalog import gh, gh_read, validate, github_sync, hf_sync
from huggingface_hub import HfApi, CommitOperationAdd, hf_hub_download, get_token
from huggingface_hub.errors import RepositoryNotFoundError

PRIVATE=os.environ.get("TAVANA_PRIVATE_REPO","")
PUBLIC="TAVANA-Lab/research"

def dump(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+"\n"

def digest(data):
    return hashlib.sha256(data).hexdigest()

def ghcli(*args):
    p=subprocess.run(["gh",*args],capture_output=True,encoding="utf-8",timeout=600)
    if p.returncode: raise RuntimeError("GitHub CLI failed: "+args[0])
    return p.stdout

def bilingual(en,fa,label):
    check(isinstance(en,str) and isinstance(fa,str) and len(re.findall(r"[A-Za-z]",en))>=8 and len(re.findall(r"[\u0621-\u06ff]",fa))>=8, "missing bilingual "+label)

def build(candidate, root):
    candidate=Path(candidate).resolve()
    check(not (candidate/"input").is_symlink() and not (candidate/"card-spec.json").is_symlink(),"symlink")
    spec=json.loads((candidate/"card-spec.json").read_text(encoding="utf-8"))
    bundle=root/"bundle"
    prepare(candidate/"input",bundle,canonical_lf=True)
    m=json.loads((bundle/"manifest.json").read_text(encoding="utf-8"))
    for stem in ("title","summary","limitations"):
        bilingual(m.get(stem+"_en"),m.get(stem+"_fa"),stem)
    for k in ("rights_review","scientific_review","translation_review"):
        check(m.get(k)=="PASS","review required: "+k)
    check(re.fullmatch(r"[0-9a-f]{40,64}",m["source_revision"]),"pinned source revision required")
    check(spec["repo_id"].endswith("-v"+m["version"]),"version-specific HF repository required")
    prefix="https://huggingface.co/"+("datasets/" if spec["repo_type"]=="dataset" else "")+spec["repo_id"]
    check(m["url"]==prefix,"manifest target mismatch")
    check(m.get("citation_type","dataset")==("software" if spec["repo_type"]=="model" else "dataset"),"citation type mismatch")
    if spec["repo_type"]=="model":check(m["license_status"]!="not-granted","model distribution requires explicit compatible license")
    pairs=m.get("document_pairs",[])
    check(isinstance(pairs,list) and all(isinstance(s,str) and re.fullmatch(r"[A-Za-z0-9_/-]+",s) for s in pairs),"invalid document pairs")
    check("report" in pairs and len(set(pairs))==len(pairs),"report pair required")
    paths={a["path"] for a in m["artifacts"]}
    doc_paths={x+s+".md" for x in pairs for s in ("-fa","-en")}
    check(doc_paths<=paths,"missing document translation")
    check({x for x in paths if x.lower().endswith((".md",".txt",".rst",".pdf",".docx",".html"))}==doc_paths,"all narrative documents must be paired Markdown")
    for x in pairs:
        bilingual((bundle/(x+"-en.md")).read_text(encoding="utf-8"),(bundle/(x+"-fa.md")).read_text(encoding="utf-8"),x)
    check(all(not SECRET.search((bundle/p).read_bytes()) for p in doc_paths),"possible secret in document")
    card,files=inspect_bundle(bundle,spec)
    card_bytes=str(card).encode("utf-8")
    (bundle.parent/"README.md").write_bytes(card_bytes)
    file_hashes={**files,"SHA256SUMS":sha(bundle/"SHA256SUMS"),"README.md":digest(card_bytes)}
    identity={"id":m["id"],"version":m["version"],"target":spec["repo_id"],"type":spec["repo_type"],"files":file_hashes,"card_spec_sha256":digest(dump(spec).encode("utf-8"))}
    review_source=candidate/"review-source.json"
    if review_source.exists():
        check(review_source.is_file() and not review_source.is_symlink(),"invalid private source record")
        raw=review_source.read_bytes()
        check(not SECRET.search(raw),"possible credential in private source record")
        record=json.loads(raw)
        check(re.fullmatch(r"[0-9a-f]{40,64}",record.get("project_commit","")),"invalid private source commit")
        identity["private_source_sha256"]=digest(raw)
    return m,spec,bundle,card,identity,digest(dump(identity).encode("utf-8"))

def approval_line(m,h,verb="APPROVE"):
    suffix=" contract:"+m["scientific_contract"] if m.get("scientific_contract") in ("tavana-retrospective/v1","tavana-workflow-retrospective/v1","tavana-tokenizer-retrospective/v1") else ""
    return f"{verb} TAVANA-PUB-001 {m['id']} v{m['version']} sha256:{h}"+suffix

def private_repo():
    check(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",PRIVATE),"configure TAVANA_PRIVATE_REPO")
    repo=gh("repos/"+PRIVATE)
    check(repo["private"] is True and repo["owner"]["type"]=="User","approval queue must be a private user-owned repository")
    return repo["owner"]

def _owner(obj,owner):
    u=obj.get("user") or {}
    return u.get("id")==owner["id"] and u.get("login")==owner["login"]

def _comments(issue):
    pages=json.loads(ghcli("api",f"repos/{PRIVATE}/issues/{issue}/comments?per_page=100","--paginate","--slurp"))
    return [c for page in pages for c in page]

def reaction_request_body(m,h):
    return ("## Owner decision request / درخواست تصمیم مالک\n\n"
            "This is a request, NOT an approval. Review the exact release below. "
            "Only the owner may approve by adding a thumbs-up (+1) reaction to this specific comment. "
            "Remove that reaction to withdraw it before publication, or add thumbs-down (-1) to block. "
            "An explicit APPROVE/REVOKE text decision takes precedence.\n\n"
            "این کامنت درخواست تأیید است، نه مجوز انتشار. پس از بررسی بسته، مالک می‌تواند "
            "روی همین کامنت واکنش 👍 ثبت کند. حذف واکنش پیش از انتشار، تأیید را پس می‌گیرد؛ "
            "واکنش 👎 مانع انتشار است. تصمیم متنی صریح اولویت دارد.\n\n"
            f"Package identity: `{approval_line(m,h)}`")

def _request_matches(comments,m,h,owner):
    body=reaction_request_body(m,h)
    return [c for c in comments if c.get("body")==body and _owner(c,owner) and c.get("author_association")=="OWNER" and c.get("created_at")==c.get("updated_at") and c.get("created_at")]

def _check_issue(m,h,issue):
    i=gh(f"repos/{PRIVATE}/issues/{issue}")
    check(i["state"]=="open" and not i.get("pull_request"),"queue issue not open")
    check(approval_line(m,h) in i.get("body","").splitlines(),"queue identity mismatch")

def ensure_reaction_request(m,h,issue):
    # This function creates a request only; never records an approval/reaction.
    owner=private_repo();_check_issue(m,h,issue)
    comments=_comments(issue)
    # A prior explicit text decision must be resolved through the text path.
    if any(_owner(c,owner) and c.get("author_association")=="OWNER" and c.get("created_at")==c.get("updated_at") and c.get("body","").strip() in (approval_line(m,h),approval_line(m,h,"REVOKE")) for c in comments):return None
    matches=_request_matches(comments,m,h,owner)
    check(len(matches)<=1,"duplicate approval requests")
    if matches:return matches[0]["html_url"]
    check(not any(c.get("body","").startswith("## Owner decision request /") for c in comments),"existing request changed; review required")
    c=gh(f"repos/{PRIVATE}/issues/{issue}/comments","--method","POST","--input","-",payload={"body":reaction_request_body(m,h)})
    check(_owner(c,owner) and c.get("body")==reaction_request_body(m,h) and c.get("created_at")==c.get("updated_at"),"request write verification failed")
    return c["html_url"]

def verify_approval(m,h,issue,*,details=False):
    owner=private_repo();_check_issue(m,h,issue)
    comments=_comments(issue)
    valid=[c for c in comments if _owner(c,owner) and c.get("author_association")=="OWNER" and c.get("created_at")==c.get("updated_at")]
    decisions=[c for c in sorted(valid,key=lambda c:c["id"]) if c["body"].strip() in (approval_line(m,h),approval_line(m,h,"REVOKE"))]
    if decisions:
        c=decisions[-1]
        check(c["body"].strip()==approval_line(m,h),"owner approval revoked")
        result={"url":c["html_url"],"method":"owner_comment","comment_id":c["id"],"created_at":c["created_at"],"owner_id":owner["id"]}
    else:
        matches=_request_matches(comments,m,h,owner)
        check(len(matches)==1,"owner approval absent or request ambiguous")
        c=matches[0]
        pages=json.loads(ghcli("api",f"repos/{PRIVATE}/issues/comments/{c['id']}/reactions?per_page=100","--paginate","--slurp"))
        reactions=[r for page in pages for r in page if _owner(r,owner) and r.get("created_at","")>=c["created_at"]]
        plus=[r for r in reactions if r.get("content")=="+1"]
        check(len(plus)==1 and not any(r.get("content")=="-1" for r in reactions),"owner reaction absent or blocked")
        r=plus[0]
        result={"url":c["html_url"],"method":"owner_reaction","comment_id":c["id"],"reaction_id":r["id"],"created_at":r["created_at"],"owner_id":owner["id"]}
    return result if details else result["url"]

def enqueue(m,spec,h,candidate=None,bundle=None):
    private_repo()
    body=f"# {m['title_en']}\n\n# {m['title_fa']}\n\n{m['summary_en']}\n\n{m['summary_fa']}\n\nEvidence: {m['evidence']} | License: {m['license_status']} | Target: {spec['repo_id']}\n\nReview the private candidate bytes and bilingual reports before commenting. A comment must contain exactly the following line to approve; an issue body is NOT approval.\n\nپیش از تأیید، هر دو گزارش و تمام فایل‌های بسته خصوصی را بررسی کنید. متن زیر را فقط پس از تأیید انتشار به عنوان یک نظر مستقل ثبت کنید.\n\n{approval_line(m,h)}\n\n{approval_line(m,h,'REVOKE')}\n"
    if candidate is not None:
        review_source=Path(candidate)/"review-source.json"
        if review_source.exists():
            source=json.loads(review_source.read_bytes())
            body+="\nPrivate project source: https://github.com/"+PRIVATE+"/commit/"+source["project_commit"]+"\n"
        body+="\nPrivate queue location / محل صف خصوصی: `"+str(Path(candidate).resolve())+"`\n"
    if bundle is not None:
        for lang in ("en","fa"):
            report=(bundle/("report-"+lang+".md")).read_text(encoding="utf-8")
            if len(body)+len(report)<55000:
                body+="\n---\n\n# Full report ("+lang+")\n\n"+report+"\n"
            else:
                body+="\nFull report ("+lang+"): inspect the private candidate folder.\n"
    check(not SECRET.search(body.encode()),"possible secret")
    title=f"Publication review / بررسی انتشار {m['id']} v{m['version']}"
    pages=json.loads(ghcli("api",f"repos/{PRIVATE}/issues?state=all&per_page=100","--paginate","--slurp"))
    matches=[i for page in pages for i in page if i["title"]==title and approval_line(m,h) in (i.get("body") or "").splitlines() and not i.get("pull_request")]
    check(len(matches)<=1,"duplicate review issues")
    if matches:return matches[0]["html_url"]
    return ghcli("issue","create","--repo",PRIVATE,"--title",title,"--body",body).strip()

def remote_files(api,spec,revision,expected,public=False):
    kwargs={"repo_type":spec["repo_type"],"revision":revision}
    if public: kwargs["token"]=False
    actual=set(api.list_repo_files(spec["repo_id"],**kwargs))
    check(actual- {".gitattributes"}==set(expected),"unexpected/missing HF file")
    for p,h in expected.items():
        check(sha(Path(hf_hub_download(spec["repo_id"],p,**kwargs)))==h,"HF readback mismatch: "+p)

def hf_stage(spec,bundle,card,expected):
    api=HfApi()
    repo=spec["repo_id"]; typ=spec["repo_type"]
    try: info=api.repo_info(repo,repo_type=typ)
    except RepositoryNotFoundError:
        api.create_repo(repo,repo_type=typ,private=True,exist_ok=False)
        info=api.repo_info(repo,repo_type=typ)
    existing=set(api.list_repo_files(repo,repo_type=typ,revision=info.sha))-{".gitattributes"}
    if not existing:
        check(info.private is True,"refuse writing to an existing public repository")
        ops=[CommitOperationAdd(path_in_repo=p,path_or_fileobj=(str(card).encode("utf-8") if p=="README.md" else str(bundle/p))) for p in sorted(expected)]
        c=api.create_commit(repo,repo_type=typ,parent_commit=info.sha,operations=ops,commit_message="TAVANA owner-approved immutable research artifact")
        info=api.repo_info(repo,repo_type=typ)
        check(info.sha==c.oid,"concurrent HF change")
    remote_files(api,spec,info.sha,expected)
    return api,info.sha

def github_docs(m,bundle,card,rev):
    base=m["id"]+"/v"+m["version"]+"/"
    docs={p:(bundle/p).read_bytes().decode("utf-8") for p in ("manifest.json","CITATION.cff","SHA256SUMS",*[p["path"] for p in m["artifacts"] if p["path"].endswith(".md")])}
    if m.get("scientific_contract"):
        contract_file={"tavana-retrospective/v1":"retrospective.json","tavana-workflow-retrospective/v1":"workflow.json","tavana-tokenizer-retrospective/v1":"tokenizer-retrospective.json"}.get(m["scientific_contract"],"reproducibility.json")
        docs[contract_file]=(bundle/contract_file).read_bytes().decode("utf-8")
    docs["README.md"]=str(card)
    docs["HF-REVISION.txt"]=m["url"]+"/tree/"+rev+"\n"
    head=gh("repos/"+PUBLIC+"/git/ref/heads/main")["object"]["sha"]
    tree=gh("repos/"+PUBLIC+"/git/commits/"+head)["tree"]["sha"]
    items=gh("repos/"+PUBLIC+"/git/trees/"+tree+"?recursive=1")
    check(not items["truncated"],"GitHub tree truncated")
    existing={x["path"] for x in items["tree"] if x["type"]=="blob" and x["path"].startswith(base)}
    if existing:
        check(existing=={base+p for p in docs},"existing release path differs")
        for p,v in docs.items():
            r=gh("repos/"+PUBLIC+"/contents/"+base+p+"?ref="+head)
            check(base64.b64decode(r["content"]).decode("utf-8")==v,"GitHub existing document differs")
        return head,docs
    entries=[{"path":base+p,"mode":"100644","type":"blob","content":v} for p,v in docs.items()]
    t=gh("repos/"+PUBLIC+"/git/trees","--method","POST","--input","-",payload={"base_tree":tree,"tree":entries})["sha"]
    c=gh("repos/"+PUBLIC+"/git/commits","--method","POST","--input","-",payload={"message":"Publish bilingual "+m["id"]+" v"+m["version"],"tree":t,"parents":[head]})["sha"]
    gh("repos/"+PUBLIC+"/git/refs/heads/main","--method","PATCH","--input","-",payload={"sha":c,"force":False})
    for p,v in docs.items():
        r=gh("repos/"+PUBLIC+"/contents/"+base+p+"?ref="+c)
        check(base64.b64decode(r["content"]).decode("utf-8")==v,"GitHub readback mismatch")
    return c,docs

def github_release(m,docs,commit,root,gate):
    tag=m["id"].lower()+"-v"+m["version"]
    archive=root/(tag+"-documentation.zip")
    with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_STORED) as z:
        for p,v in sorted(docs.items()):
            i=zipfile.ZipInfo(p,(2026,1,1,0,0,0));i.external_attr=0o100644<<16
            z.writestr(i,v.encode("utf-8"))
    d=sha(archive)
    sidecar=root/(archive.name+".sha256");sidecar.write_bytes((d+"  "+archive.name+"\n").encode())
    pages=json.loads(ghcli("api","repos/"+PUBLIC+"/releases?per_page=100","--paginate","--slurp"))
    found=[r for page in pages for r in page if r["tag_name"]==tag]
    check(len(found)<=1,"duplicate release")
    if not found:
        notes=root/"notes.md"
        notes.write_text(m["summary_en"]+"\n\n"+m["summary_fa"]+"\n\nEvidence: "+m["evidence"]+"\n\nFull artifact: "+docs["HF-REVISION.txt"]+"\nDocumentation ZIP only; full artifact checksums in SHA256SUMS.\nبسته فشرده صرفاً مستندات است؛ مصنوعات کامل در Hugging Face قرار دارند.\n",encoding="utf-8")
        args=["release","create",tag,"--repo",PUBLIC,"--target",commit,"--draft","--title",m["id"]+" v"+m["version"]+" | "+m["title_en"],"--notes-file",str(notes)]
        if m["status"]!="validated":args.append("--prerelease")
        ghcli(*args)
    r=json.loads(ghcli("release","view",tag,"--repo",PUBLIC,"--json","assets,isDraft,isPrerelease,url,tagName"))
    check(r["isPrerelease"]==(m["status"]!="validated"),"release status mismatch")
    for f in (archive,sidecar):
        assets={a["name"]:a for a in r["assets"]}
        if f.name not in assets:
            check(r["isDraft"],"refuse modifying public release")
            ghcli("release","upload",tag,str(f),"--repo",PUBLIC)
        dest=root/("download-"+f.name);dest.mkdir(exist_ok=True)
        ghcli("release","download",tag,"--repo",PUBLIC,"--pattern",f.name,"--dir",str(dest),"--clobber")
        check(sha(dest/f.name)==sha(f),"GitHub asset digest mismatch")
    if r["isDraft"]:
        gate()
        ghcli("release","edit",tag,"--repo",PUBLIC,"--draft=false")
    final=json.loads(ghcli("release","view",tag,"--repo",PUBLIC,"--json","isDraft,url"))
    check(not final["isDraft"],"GitHub release not public")
    target=gh("repos/"+PUBLIC+"/commits/"+tag)["sha"]
    for p,v in docs.items():
        x=gh("repos/"+PUBLIC+"/contents/"+m["id"]+"/v"+m["version"]+"/"+p+"?ref="+target)
        check(base64.b64decode(x["content"]).decode("utf-8")==v,"release tag content mismatch")
    return final["url"],target,d

def public_preflight(m,spec):
    for target in (PUBLIC,"TAVANA-Lab/website","TAVANA-Lab/.github"):
        r=gh("repos/"+target)
        check(r.get("private") is False and r.get("permissions",{}).get("push") is True,"public GitHub write access required: "+target)
    raw,_=gh_read(PUBLIC,"releases.json")
    registry=validate(raw)
    for r in registry["releases"]:
        if (r["id"],r["version"])==(m["id"],m["version"]):
            check(all(r.get(k)==m[k] for k in ("url","status","evidence","title_en","title_fa","summary_en","summary_fa","license_status")),"release identity already registered with different metadata")

def register(m,rev,ghurl,target,ziphash):
    raw,blob=gh_read(PUBLIC,"releases.json")
    registry=validate(raw)
    r={k:m[k] for k in ("id","version","status","evidence","title_en","title_fa","summary_en","summary_fa","license_status","url")}
    r["scientific_contract"]=m["scientific_contract"]
    r.update(revision=rev,report_en=m["url"]+"/blob/"+rev+"/report-en.md",report_fa=m["url"]+"/blob/"+rev+"/report-fa.md",github="https://github.com/"+PUBLIC+"/tree/"+target+"/"+m["id"]+"/v"+m["version"],github_release=ghurl,bundle_sha256=ziphash,bundle_scope="documentation",doi=None)
    existing=[x for x in registry["releases"] if (x["id"],x["version"])==(m["id"],m["version"])]
    if existing:check(existing==[r],"registry release conflict")
    else:
        registry["releases"].append(r)
        raw=dump(registry);validate(raw)
        gh("repos/"+PUBLIC+"/contents/releases.json","--method","PUT","--input","-",payload={"message":"Register verified "+m["id"]+" v"+m["version"],"branch":"main","sha":blob,"content":base64.b64encode(raw.encode()).decode()})
        check(gh_read(PUBLIC,"releases.json")[0]==raw,"registry readback mismatch")
    check(gh_read(PUBLIC,"releases.json")[0]==raw,"registry changed before sync; retry")
    github_sync(raw,registry,True); hf_sync(raw,registry,True)
    receipts=github_sync(raw,registry,False)+hf_sync(raw,registry,False)
    check(all(r["status"]=="unchanged" for r in receipts),"catalog drift after sync; retry")
    check(gh_read(PUBLIC,"releases.json")[0]==raw,"registry changed during sync; retry")

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("candidate",type=Path);p.add_argument("--enqueue",action="store_true");p.add_argument("--issue",type=int);p.add_argument("--apply",action="store_true");a=p.parse_args()
    check(not(a.enqueue and a.apply),"choose enqueue or apply")
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);m,spec,bundle,card,identity,h=build(a.candidate,root)
        print(dump({"status":"READY_FOR_REVIEW","id":m["id"],"version":m["version"],"approval_sha256":h,"files":len(identity["files"])}))
        if a.enqueue or a.apply:
            validate_science(m,bundle)
            validate_public_privacy(bundle,spec,card)
        if a.enqueue: print(enqueue(m,spec,h,a.candidate,bundle));return
        if not a.apply:return
        check(a.issue is not None,"private approval issue required")
        def gate():return verify_approval(m,h,a.issue)
        approval_evidence=verify_approval(m,h,a.issue,details=True)
        approval=approval_evidence["url"]
        check(bool(get_token()),"HF authentication required; configure scoped service token")
        public_preflight(m,spec)
        card.validate()
        api,rev=hf_stage(spec,bundle,card,identity["files"])
        gate()
        info=api.repo_info(spec["repo_id"],repo_type=spec["repo_type"])
        check(info.sha==rev,"HF head changed after verification")
        if info.private:api.update_repo_settings(spec["repo_id"],repo_type=spec["repo_type"],private=False)
        remote_files(api,spec,rev,identity["files"],public=True)
        check(api.repo_info(spec["repo_id"],repo_type=spec["repo_type"],token=False).sha==rev,"public HF head mismatch")
        gate()
        commit,docs=github_docs(m,bundle,card,rev)
        gate()
        ghurl,target,z=github_release(m,docs,commit,root,gate)
        gate()
        register(m,rev,ghurl,target,z)
        print(dump({"status":"PUBLISHED_VERIFIED","approval":approval,"approval_evidence":approval_evidence,"approval_sha256":h,"hf_revision":rev,"github_revision":target,"github_release":ghurl,"documentation_zip_sha256":z}))
if __name__=="__main__":
    try:main()
    except (ValueError,RuntimeError,OSError,KeyError) as e:
        print("PUBLICATION_FAILED: "+type(e).__name__+": "+str(e),file=__import__("sys").stderr)
        raise SystemExit(2)
