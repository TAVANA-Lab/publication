#!/usr/bin/env python3
"""Prepare or upload a reviewed model/dataset handoff using the official HF SDK.
Default: local validation only. --apply stages to a NEW PRIVATE repo only.
Public promotion is separate; no automatic visibility changes.
"""
import argparse, hashlib, json, re
from pathlib import Path, PurePosixPath
from huggingface_hub import HfApi, ModelCard, ModelCardData, DatasetCard, DatasetCardData, CommitOperationAdd, hf_hub_download
from prepare_release import sha, SECRET, TEXT_SUFFIXES

def require(ok,msg):
    if not ok: raise ValueError(msg)

def inspect_bundle(root, spec):
    root=Path(root).resolve()
    m=json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    require(m["schema_version"]==1 and re.fullmatch(r"TR-\d{3,}",m["id"]), "invalid manifest")
    require(re.fullmatch(r"\d+\.\d+(?:\.\d+)?",m["version"]), "invalid version")
    require(m["status"] in ("pilot","technical-report","validated") and m["evidence"] in ("E0","E1","E2","E3"),"invalid evidence metadata")
    require(m["status"]!="validated" or m["evidence"]=="E3","validated requires E3")
    require(spec["repo_type"] in ("model","dataset"),"invalid repository type")
    require(re.fullmatch(r"TAVANA-Lab/[A-Za-z0-9][A-Za-z0-9_.-]{0,90}",spec["repo_id"]), "invalid target namespace")
    require(spec["repo_id"].split("/")[1] not in (".",".."),"invalid repository name")
    for key in ("intended_use_en","intended_use_fa","methods_en","methods_fa","limitations_en","limitations_fa","provenance_en","provenance_fa","evaluation_en","evaluation_fa"):
        require(isinstance(spec.get(key),str) and spec[key].strip() and "REPLACE" not in spec[key], "missing "+key)
        if key.endswith("_fa"): require(re.search(r"[\u0600-\u06ff]",spec[key]), "Persian missing: "+key)
    require(spec.get("license_status")==m["license_status"],"license mismatch")
    require(not SECRET.search(json.dumps(spec,ensure_ascii=False).encode()),"possible credential in card spec")
    declared={}
    for line in (root/"SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest,p=line.split("  ",1); q=PurePosixPath(p)
        require(p==q.as_posix() and not q.is_absolute() and ".." not in q.parts and "\\" not in p and ":" not in p and not any(t.startswith(".") for t in q.parts), "unsafe path")
        require(p not in declared and re.fullmatch("[0-9a-f]{64}",digest), "invalid checksum")
        f=root/p
        require(f.is_file() and not any(t.is_symlink() for t in [f,*f.parents] if t!=root and root in t.parents) and sha(f)==digest,"artifact mismatch: "+p)
        if f.suffix.lower() in TEXT_SUFFIXES:
            with f.open("rb") as stream:
                prev=b""
                for b in iter(lambda:stream.read(1024*1024),b""):
                    require(not SECRET.search(prev+b),"possible credential in "+p)
                    prev=b[-4096:]
        declared[p]=digest
    require(set(declared)|{"SHA256SUMS"}=={p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()},"unexpected file")
    require(not any(p.is_symlink() for p in root.rglob("*")),"symlink")
    require({"manifest.json","CITATION.cff","report-fa.md","report-en.md"}<=declared.keys(),"missing required artifacts")
    require("README.md" not in declared,"generated card would overwrite source")
    require({a["path"] for a in m["artifacts"]}|{"manifest.json","CITATION.cff"}==set(declared),"manifest mismatch")
    for a in m["artifacts"]:require(declared[a["path"]]==a["sha256"],"manifest digest mismatch")
    common={"language":["fa","en"],"tags":["tavana","cpu-first",m["status"]]}
    if spec["license_status"]!="not-granted":
        require(isinstance(spec.get("license"),str) and spec["license"]==spec["license_status"],"explicit license metadata required")
        common["license"]=spec["license"]
    if spec["repo_type"]=="model":
        require(re.fullmatch(r"[^/\s]+/[^/\s]+",spec.get("base_model","")) and re.fullmatch(r"[0-9a-f]{40}",spec.get("base_revision","")),"pinned base model required")
        require(any(p.endswith((".safetensors",".gguf")) for p in declared),"model artifact missing")
        common.update(base_model=spec["base_model"])
        if spec.get("pipeline_tag"):common["pipeline_tag"]=spec["pipeline_tag"]
        data=ModelCardData(**common); cls=ModelCard
        provenance="\nBase model: https://huggingface.co/"+spec["base_model"]+"/tree/"+spec["base_revision"]+"\n"
    else:
        require(any(p.endswith((".jsonl",".parquet",".csv",".arrow")) for p in declared),"dataset artifact missing")
        data=DatasetCardData(pretty_name=m["title_en"],**common);cls=DatasetCard;provenance=""
        if spec.get("configs"):data.configs=spec["configs"]
    body=f"# {m['title_en']}\n\n**TAVANA AI Research · {m['id']} v{m['version']} · {m['status']} · {m['evidence']}**\n{provenance}\n"
    for key,title in (("intended_use","Intended use"),("methods","Methods"),("provenance","Provenance"),("evaluation","Evaluation"),("limitations","Limitations")):
        body+="## "+title+"\n\n"+spec[key+"_en"]+"\n\n"
    body+="Reuse license: "+spec["license_status"]+".\n\n## فارسی\n\n# "+m["title_fa"]+"\n\n"
    for key,title in (("intended_use","کاربرد"),("methods","روش"),("provenance","منشأ"),("evaluation","ارزیابی"),("limitations","محدودیت‌ها")):
        body+="## "+title+"\n\n"+spec[key+"_fa"]+"\n\n"
    body+="مجوز بازاستفاده: "+spec["license_status"]+".\n\n[English report](report-en.md) | [گزارش فارسی](report-fa.md) | [Citation](CITATION.cff)\n"
    card=cls("---\n"+data.to_yaml()+"\n---\n\n"+body)
    return card,declared

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("bundle",type=Path);ap.add_argument("spec",type=Path);ap.add_argument("--card-out",type=Path,required=True);ap.add_argument("--validate-hub",action="store_true");ap.add_argument("--apply",action="store_true")
    a=ap.parse_args()
    spec=json.loads(a.spec.read_text(encoding="utf-8"));root=a.bundle.resolve()
    require(root not in a.card_out.resolve().parents,"card output must be outside immutable bundle")
    card,files=inspect_bundle(root,spec)
    if a.validate_hub or a.apply:card.validate()
    a.card_out.write_text(str(card),encoding="utf-8")
    print(json.dumps({"status":"CARD_READY","target":spec["repo_id"],"artifact_count":len(files)+1,"card_sha256":sha(a.card_out),"hub_validation":a.validate_hub or a.apply}))
    if not a.apply:return
    api=HfApi()
    # No exist_ok: avoid overwriting any existing repository.
    api.create_repo(spec["repo_id"],repo_type=spec["repo_type"],private=True,exist_ok=False)
    info=api.repo_info(spec["repo_id"],repo_type=spec["repo_type"])
    require(info.private is True,"target must be private")
    ops=[CommitOperationAdd(path_in_repo=p,path_or_fileobj=str(root/p)) for p in sorted(set(files)|{"SHA256SUMS"})]
    ops.append(CommitOperationAdd(path_in_repo="README.md",path_or_fileobj=str(a.card_out)))
    c=api.create_commit(spec["repo_id"],repo_type=spec["repo_type"],parent_commit=info.sha,operations=ops,commit_message="Stage reviewed TAVANA research artifact")
    expected={**files,"SHA256SUMS":sha(root/"SHA256SUMS"),"README.md":sha(a.card_out)}
    for p,digest in expected.items():
        cached=hf_hub_download(spec["repo_id"],p,repo_type=spec["repo_type"],revision=c.oid)
        require(sha(Path(cached))==digest,"remote digest mismatch: "+p)
    print(json.dumps({"status":"PRIVATE_STAGE_VERIFIED","repo":spec["repo_id"],"revision":c.oid,"files":len(expected)}))
if __name__=="__main__":main()
