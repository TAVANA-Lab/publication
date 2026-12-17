#!/usr/bin/env python3
"""TAVANA public catalog synchronization. Python 3.10+, gh CLI.
Optional HF writes use the official huggingface_hub SDK and its configured authentication.
No research artifacts are modified. Default is dry-run.
"""
import argparse, base64, hashlib, html, json, re, subprocess, sys
from urllib.parse import urlparse
from html.parser import HTMLParser

ORG = "TAVANA-Lab"
BEGIN = "<!-- TAVANA:RELEASES:BEGIN -->"
END = "<!-- TAVANA:RELEASES:END -->"

def require(ok, message):
    if not ok:
        raise ValueError(message)

def validate(raw):
    m = json.loads(raw)
    require(m.get("schema_version") == 1 and m.get("brand") == ORG and m.get("logo_version") == "1.1", "catalog identity mismatch")
    seen = set()
    require(isinstance(m.get("releases"), list), "releases must be a list")
    for r in m["releases"]:
        require(re.fullmatch(r"TR-\d{3,}", r["id"]) and re.fullmatch(r"\d+\.\d+(?:\.\d+)?", r["version"]), "invalid release identity")
        key = (r["id"],r["version"])
        require(key not in seen, "duplicate release")
        seen.add(key)
        require(r["status"] in ("pilot","technical-report","validated") and r["evidence"] in ("E0","E1","E2","E3"), "invalid status")
        require(r["status"] != "validated" or r["evidence"] == "E3", "validated status requires E3")
        if r.get("scientific_contract")=="tavana-tokenizer-retrospective/v1":require(r["status"]=="technical-report" and r["evidence"]=="E1","tokenizer report requires E1 technical-report")
        if r.get("scientific_contract")=="tavana-workflow-retrospective/v1":require(r["status"]=="technical-report" and r["evidence"]=="E1","workflow report requires E1 technical-report")
        if r.get("scientific_contract")=="tavana-retrospective/v1":require(r["status"]=="technical-report" and r["evidence"] in ("E1","E2"),"retrospective report cannot be validated/E3")
        for k in ("title_en","title_fa","summary_en","summary_fa","license_status"):
            require(isinstance(r[k],str) and r[k].strip(), "missing "+k)
        require(bool(re.search(r"[\u0600-\u06ff]",r["title_fa"]+r["summary_fa"])), "Persian metadata missing")
        require(bool(re.fullmatch(r"[0-9a-f]{40,64}",r["revision"])), "invalid HF revision")
        for k in ("url","report_en","report_fa","github","github_release"):
            if k in ("github","github_release") and not r.get(k): continue
            u = urlparse(r[k])
            require(u.scheme=="https" and u.netloc in ("github.com","huggingface.co") and not u.query and not u.fragment, "invalid public URL")
            require(u.path.startswith(("/datasets/"+ORG+"/","/"+ORG+"/")), "unexpected publication namespace")
        for k in ("report_en","report_fa"):
            require("/blob/"+r["revision"]+"/" in r[k], "report must be revision-pinned")
    return m

def block(m, mode):
    e=html.escape
    def a(url,label): return '<a href="'+e(url,quote=True)+'">'+e(label)+'</a>'
    def entry(r,fa=False):
        title=e(r["title_fa" if fa else "title_en"])
        summary=e(r["summary_fa" if fa else "summary_en"])
        title=e(r["id"])+" — "+title+" v"+e(r["version"])
        links=[a(r["url"],"مجموعه‌داده / محصول" if fa else "Research artifact"),a(r["report_fa"],"گزارش فارسی"),a(r["report_en"],"English report")]
        if r.get("github"): links.append(a(r["github"],"GitHub"))
        if r.get("github_release"): links.append(a(r["github_release"],"بسته انتشار" if fa else "Release bundle"))
        statuses={"pilot":("Exploratory","مقدماتی"),"technical-report":("Technical report","گزارش فنی"),"validated":("Validated","اعتبارسنجی‌شده")}
        label=statuses[r["status"]][int(fa)]+" · "+r["evidence"]
        science=("Scientific reporting structure checked; independent reproduction not established." if r.get("scientific_contract")=="tavana-reproducibility/v1" else "Legacy technical note; experimental reproducibility not established.")
        if fa:science=("ساختار گزارش علمی بررسی شده؛ بازتولید مستقل احراز نشده است." if r.get("scientific_contract")=="tavana-reproducibility/v1" else "یادداشت فنی پیشین؛ بازتولیدپذیری آزمایش احراز نشده است.")
        if r.get("scientific_contract")=="tavana-retrospective/v1":
            science="Retrospective evidence report; independent reproduction not established." if not fa else "\u06af\u0632\u0627\u0631\u0634 \u06af\u0630\u0634\u062a\u0647\u200c\u0646\u06af\u0631 \u0634\u0648\u0627\u0647\u062f\u061b \u0628\u0627\u0632\u062a\u0648\u0644\u06cc\u062f \u0645\u0633\u062a\u0642\u0644 \u0627\u062d\u0631\u0627\u0632 \u0646\u0634\u062f\u0647 \u0627\u0633\u062a."
        if r.get("scientific_contract")=="tavana-workflow-retrospective/v1":
            science="Historical synthetic workflow evidence; model quality and independent reproduction not established." if not fa else "\u0634\u0648\u0627\u0647\u062f \u062a\u0627\u0631\u06cc\u062e\u06cc \u06af\u0631\u062f\u0634 \u06a9\u0627\u0631 \u0645\u0635\u0646\u0648\u0639\u06cc\u061b \u06a9\u06cc\u0641\u06cc\u062a \u0645\u062f\u0644 \u0648 \u0628\u0627\u0632\u062a\u0648\u0644\u06cc\u062f \u0645\u0633\u062a\u0642\u0644 \u0627\u062d\u0631\u0627\u0632 \u0646\u0634\u062f\u0647 \u0627\u0633\u062a."
        if r.get("scientific_contract")=="tavana-tokenizer-retrospective/v1":
            science="Historical aggregate tokenizer evidence; no model quality or independent reproduction established." if not fa else "\u0634\u0648\u0627\u0647\u062f \u062a\u062c\u0645\u06cc\u0639\u06cc \u062a\u0627\u0631\u06cc\u062e\u06cc \u062a\u0648\u06a9\u0646\u200c\u0633\u0627\u0632\u06cc\u061b \u0628\u062f\u0648\u0646 \u0627\u062d\u0631\u0627\u0632 \u06a9\u06cc\u0641\u06cc\u062a \u0645\u062f\u0644 \u06cc\u0627 \u0628\u0627\u0632\u062a\u0648\u0644\u06cc\u062f \u0645\u0633\u062a\u0642\u0644."
        license_label="مجوز بازاستفاده: " if fa else "Reuse license: "
        license_value=("اعطا نشده" if fa else "not granted") if r["license_status"]=="not-granted" else r["license_status"]
        return '<h3>'+title+'</h3>\n<p>'+e(label)+' — '+summary+'</p>\n<p>'+ ' · '.join(links)+'</p>\n<p>'+e(science)+'</p>\n<p>'+e(license_label+license_value)+'</p>'
    en="\n".join(entry(r) for r in m["releases"])
    fa="\n".join(entry(r,True) for r in m["releases"])
    if mode=="html":
        return '<section id="research"><h2>Research releases</h2>\n'+en+'\n<div lang="fa" dir="rtl"><h2>انتشارهای پژوهشی</h2>\n'+fa+'\n</div></section>'
    return '<h2>Research releases</h2>\n'+en+'\n<div dir="rtl" lang="fa"><h2>انتشارهای پژوهشی</h2>\n'+fa+'\n</div>'

def external_links(source):
    # HF static Spaces run in sandboxed iframes. Top-level navigation is
    # blocked, but user-activated popups are supported. Keep local anchors local.
    class Anchors(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.edits=[]
            self.offsets=[0]
            for line in source.splitlines(keepends=True):
                self.offsets.append(self.offsets[-1]+len(line))
        def handle_starttag(self, tag, attrs):
            if tag!="a":return
            d=dict(attrs)
            href=d.get("href") or ""
            if urlparse(href).scheme.lower() not in ("http","https") and not href.startswith("//"):return
            rel=(d.get("rel") or "").split()
            if d.get("target")=="_blank" and {"noopener","noreferrer"}<=set(rel):return
            rel=[v for v in rel if v.lower()!="opener"]
            for v in ("noopener","noreferrer"):
                if v not in rel:rel.append(v)
            kept=[(k,v) for k,v in attrs if k not in ("target","rel")]
            kept.extend([("target","_blank"),("rel"," ".join(rel))])
            new="<a"+"".join(" "+k if v is None else " "+k+'="'+html.escape(v,quote=True)+'"' for k,v in kept)+">"
            line,col=self.getpos();start=self.offsets[line-1]+col
            self.edits.append((start,start+len(self.get_starttag_text()),new))
    parser=Anchors();parser.feed(source);parser.close()
    for start,end,new in reversed(parser.edits):source=source[:start]+new+source[end:]
    return source

def render(m,source,mode):
    result=_render(m,source,mode)
    return external_links(result) if mode=="html" else result

def _render(m, source, mode):
    managed=BEGIN+"\n"+block(m,mode)+"\n"+END
    if BEGIN in source or END in source:
        require(source.count(BEGIN)==source.count(END)==1 and source.index(BEGIN)<source.index(END),"invalid markers")
        return source[:source.index(BEGIN)]+managed+source[source.index(END)+len(END):]
    # First migration: preserve every mission section, retire only legacy release listings.
    if mode=="html":
        source,n=re.subn(r'<section id="research">[\s\S]*?</section>',lambda _:managed,source,count=1)
        require(n==1,"legacy research section not found")
        source=re.sub(r'<section lang="en"><h2>GitHub research archive</h2>[\s\S]*?</section>','',source)
    elif mode=="github":
        source,n=re.subn(r'## Research releases\n[\s\S]*?(?=\nWe publish findings)',lambda _:managed+"\n",source,count=1)
        require(n==1,"legacy English profile listing not found")
        source,n=re.subn(r'<h2>انتشارهای پژوهشی</h2>\n<p><strong>TR-001[\s\S]*?(?=<p>یافته‌ها)','',source,count=1)
        require(n==1,"legacy Persian profile listing not found")
    elif mode=="hf-card":
        source,n=re.subn(r'## Research releases\n[\s\S]*?(?=\n---)',lambda _:managed+"\n",source,count=1)
        require(n==1,"legacy HF card listing not found")
        source,n=re.subn(r'<h2>انتشارهای پژوهشی</h2>\n<p><a href=[\s\S]*?(?=</div>)','',source,count=1)
        require(n==1,"legacy Persian HF listing not found")
        source=re.sub(r'\n\[TR-001 v0\.1 — GitHub mirror[^\n]*\n?','\n',source)
    else:
        raise ValueError("unknown mode")
    require(_render(m,source,mode)==source,"non-idempotent rendering")
    return source

def gh(*args, payload=None):
    p=subprocess.run(["gh","api",*args],input=None if payload is None else json.dumps(payload,ensure_ascii=True).encode("utf-8"),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
    if p.returncode: raise RuntimeError("GitHub API request failed: "+args[0])
    return json.loads(p.stdout)

def gh_read(repo,path):
    r=gh("repos/"+repo+"/contents/"+path+"?ref=main")
    return base64.b64decode(r["content"]).decode("utf-8"),r["sha"]

def github_sync(raw,m,apply):
    receipts=[]
    for repo,path,mode in ((ORG+"/website","index.html","html"),(ORG+"/website","releases.json","json"),(ORG+"/.github","profile/README.md","github")):
        old,sha=gh_read(repo,path)
        new=raw if mode=="json" else render(m,old,mode)
        state="unchanged" if old==new else "planned"
        if apply and old!=new:
            gh("repos/"+repo+"/contents/"+path,"--method","PUT","--input","-",payload={"message":"Sync canonical TAVANA release catalog","branch":"main","sha":sha,"content":base64.b64encode(new.encode("utf-8")).decode("ascii")})
            require(gh_read(repo,path)[0]==new,"GitHub readback mismatch")
            state="verified"
        receipt={"target":repo+"/"+path,"status":state}
        receipts.append(receipt);print(json.dumps(receipt,ensure_ascii=True))
    return receipts

def hf_sync(raw,m,apply):
    from huggingface_hub import HfApi, hf_hub_download, CommitOperationAdd
    from pathlib import Path
    api=HfApi()
    receipts=[]
    for repo in (ORG+"/README",ORG+"/website"):
        rev=api.space_info(repo).sha
        changes={}
        paths=[("index.html","html"),("releases.json","json")]
        if repo.endswith("/README"): paths.append(("README.md","hf-card"))
        for path,mode in paths:
            old=Path(hf_hub_download(repo,path,repo_type="space",revision=rev)).read_bytes().decode("utf-8")
            new=raw if mode=="json" else render(m,old,mode)
            if old!=new: changes[path]=new
        state="unchanged" if not changes else "planned"
        if apply and changes:
            c=api.create_commit(repo_id=repo,repo_type="space",parent_commit=rev,commit_message="Sync canonical TAVANA release catalog",operations=[CommitOperationAdd(path_in_repo=p,path_or_fileobj=v.encode("utf-8")) for p,v in changes.items()])
            for p,v in changes.items():
                require(Path(hf_hub_download(repo,p,repo_type="space",revision=c.oid)).read_bytes().decode("utf-8")==v,"HF readback mismatch")
            state="verified"
        receipt={"target":repo,"status":state,"changed":list(changes)}
        receipts.append(receipt);print(json.dumps(receipt,ensure_ascii=True))
    return receipts

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--platform",choices=["github","hf","all"],default="github")
    ap.add_argument("--apply",action="store_true")
    ap.add_argument("--render-stdin",choices=["html","github","hf-card"])
    args=ap.parse_args()
    if args.render_stdin:
        obj=json.load(sys.stdin); m=validate(obj["registry"])
        print(json.dumps({"content":render(m,obj["source"],args.render_stdin)},ensure_ascii=True))
        return
    raw,_=gh_read(ORG+"/research","releases.json")
    m=validate(raw)
    print(json.dumps({"registry_sha256":hashlib.sha256(raw.encode()).hexdigest(),"releases":len(m["releases"]),"apply":args.apply}))
    if args.platform in ("hf","all"):
        import huggingface_hub
        if args.apply:
            require(bool(huggingface_hub.get_token()),"HF authentication not configured")
    if args.platform in ("github","all"): github_sync(raw,m,args.apply)
    if args.platform in ("hf","all"): hf_sync(raw,m,args.apply)

if __name__=="__main__":
    try: main()
    except Exception as e:
        print("ERROR: "+type(e).__name__+": "+str(e) if isinstance(e,ValueError) else "ERROR: "+type(e).__name__,file=sys.stderr)
        sys.exit(1)
