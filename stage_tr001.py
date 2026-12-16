#!/usr/bin/env python3
"""Reconstruct the already-public TR-001 v0.1 evidence bundle from its pinned HF revision."""
import argparse, hashlib, json, shutil, tempfile, zipfile
from pathlib import Path
from huggingface_hub import hf_hub_download
from prepare_release import prepare, sha

REPO="TAVANA-Lab/TR-001-granite-knowledge-pilot"
REV="989d1af35187cb7f4c0bdb556022512312f8f214"
FILES={"TR-001-EN.md":"report-en.md","TR-001-FA.md":"report-fa.md","README.md":"dataset-card.md","protocol.json":"protocol.json","training-receipt.json":"training-receipt.json","data/baseline.jsonl":"data/baseline.jsonl","data/post_adaptation.jsonl":"data/post_adaptation.jsonl","data/adaptation.jsonl":"data/adaptation.jsonl"}
def build(out):
    out=Path(out).resolve()
    if out.exists(): raise ValueError("output must be new")
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        src=Path(tmp)/"input"; src.mkdir()
        artifacts=[]
        for remote,local in sorted(FILES.items()):
            p=src/local; p.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(hf_hub_download(REPO,remote,repo_type="dataset",revision=REV,token=False),p)
            artifacts.append({"path":local,"sha256":sha(p)})
        expected={"baseline":21,"post_adaptation":11,"adaptation":12}
        for name,count in expected.items():
            rows=[json.loads(x) for x in (src/"data"/(name+".jsonl")).read_text(encoding="utf-8").splitlines() if x.strip()]
            if len(rows)!=count: raise ValueError("row count mismatch: "+name)
        m={"schema_version":1,"id":"TR-001","version":"0.1","status":"pilot","evidence":"E2","title_en":"TAVANA TR-001: Granite Knowledge Acquisition Pilot","title_fa":"مطالعه مقدماتی یادگیری دانش Granite","date":"2026-12-16","authors":[{"name":"TAVANA AI Research"}],"url":"https://huggingface.co/datasets/"+REPO+"/tree/"+REV,"license_status":"not-granted","limitations_en":"Exploratory, single seed, no independent replication; selected paraphrases not untouched evaluation.","limitations_fa":"مقدماتی، تک‌Seed، بدون تکرار مستقل؛ بازنویسی‌های انتخابی آزمون دست‌نخورده نیستند.","source_revision":REV,"artifacts":artifacts}
        (src/"manifest.json").write_text(json.dumps(m,ensure_ascii=False),encoding="utf-8")
        a=prepare(src,out/"bundle"); b=prepare(src,Path(tmp)/"repeat")
        if (out/"bundle"/"SHA256SUMS").read_bytes()!=(Path(tmp)/"repeat"/"SHA256SUMS").read_bytes(): raise ValueError("non-deterministic staging")
        def archive(root,path):
            with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_STORED) as z:
                for p in sorted(root.rglob("*")):
                    if p.is_file():
                        i=zipfile.ZipInfo(p.relative_to(root).as_posix(),(2026,12,16,0,0,0)); i.external_attr=0o100644<<16
                        z.writestr(i,p.read_bytes())
        zip_path=out/"TR-001-v0.1-evidence.zip"; archive(out/"bundle",zip_path)
        repeat=Path(tmp)/"repeat.zip"; archive(Path(tmp)/"repeat",repeat)
        if sha(zip_path)!=sha(repeat): raise ValueError("non-deterministic archive")
        with zipfile.ZipFile(zip_path) as z:
            for line in z.read("SHA256SUMS").decode().splitlines():
                digest,name=line.split("  ",1)
                if hashlib.sha256(z.read(name)).hexdigest()!=digest: raise ValueError("archive hash mismatch")
        (out/"TR-001-v0.1-evidence.zip.sha256").write_text(sha(zip_path)+"  "+zip_path.name+"\n",encoding="ascii")
        print(json.dumps({"status":"PASS","source_revision":REV,"rows":expected,"files":a["files"],"zip_sha256":sha(zip_path),"bytes":zip_path.stat().st_size,"deterministic":True}))
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("output"); build(p.parse_args().output)
