#!/usr/bin/env python3
"""Read-only replay of real TR-001 data; mutation and approval tests are fixtures."""
import copy,json,shutil,sys,tempfile
from pathlib import Path
from unittest.mock import patch
import release_pipeline as p
from prepare_release import sha,prepare

def expect_reject(fn):
    try:fn()
    except (ValueError,KeyError,FileNotFoundError):return
    raise AssertionError("invalid input accepted")

def main(real):
    with tempfile.TemporaryDirectory() as t:
        root=Path(t); candidate=root/"candidate"; src=candidate/"input"; src.mkdir(parents=True)
        for file in ("report-en.md","report-fa.md","protocol.json","training-receipt.json","data/baseline.jsonl","data/post_adaptation.jsonl","data/adaptation.jsonl"):
            dst=src/file;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(real/file,dst)
        m=json.loads((real/"manifest.json").read_text(encoding="utf-8"))
        m.update(url="https://huggingface.co/datasets/TAVANA-Lab/tr-001-replay-v0.1",summary_en="Read-only replay of the previously published research.",summary_fa="بازاجرای فقط خواندنی پژوهش منتشرشده پیشین.",document_pairs=["report"],rights_review="PASS",scientific_review="PASS",translation_review="PASS",artifacts=[{"path":f.relative_to(src).as_posix(),"sha256":sha(f)} for f in sorted(src.rglob("*")) if f.is_file()])
        spec={"repo_type":"dataset","repo_id":"TAVANA-Lab/tr-001-replay-v0.1","license_status":"not-granted"}
        for k in ("intended_use","methods","limitations","provenance","evaluation"):
            spec[k+"_en"]="Read-only fixture using the published evidence."
            spec[k+"_fa"]="نمونه آزمون فقط خواندنی از شواهد منتشرشده."
        def save():
            (src/"manifest.json").write_text(json.dumps(m,ensure_ascii=False),encoding="utf-8")
            (candidate/"card-spec.json").write_text(json.dumps(spec,ensure_ascii=False),encoding="utf-8")
        save()
        def build(n):
            dst=root/n;dst.mkdir();return p.build(candidate,dst)
        a=build("a");b=build("b")
        assert a[-1]==b[-1]
        assert a[4]["files"]["report-fa.md"]==sha(real/"report-fa.md")
        assert a[4]["files"]["report-en.md"]==sha(real/"report-en.md")
        a[3].validate()
        for key,bad in [("summary_fa","English"),("rights_review","PENDING"),("scientific_review","PENDING"),("translation_review","PENDING"),("document_pairs",[]),("source_revision","main")]:
            old=m[key];m[key]=bad;save();expect_reject(lambda:build("reject-"+key));m[key]=old;save()
        report=src/"report-fa.md";old=report.read_bytes();report.unlink()
        expect_reject(lambda:build("missing-fa"));report.write_bytes(old)
        report.write_bytes(old+b"changed");expect_reject(lambda:build("tampered"));report.write_bytes(old)
        spec["methods_en"]="An explicitly changed test method.";save();assert build("changed-card")[-1]!=a[-1]
        # Private approval control fixture. No comments are created on GitHub.
        h=a[-1];owner={"id":123,"login":"owner","type":"User"}
        issue={"state":"open","body":p.approval_line(m,h)}
        def comment(body,user=owner,i=1,association="OWNER",edited=False):
            return {"user":user,"id":i,"author_association":association,"body":body,"created_at":"t","updated_at":"u" if edited else "t","html_url":"fixture"}
        def decision(comments):
            with patch.object(p,"private_repo",return_value=owner),patch.object(p,"gh",return_value=issue),patch.object(p,"ghcli",return_value=json.dumps([comments])):
                return p.verify_approval(m,h,1)
        approve=comment(p.approval_line(m,h))
        assert decision([approve])=="fixture"
        for comments in ([],[comment(p.approval_line(m,h),{"id":321,"login":"other"})],[comment(p.approval_line(m,"0"*64))],[comment(p.approval_line(m,h),edited=True)],[comment(p.approval_line(m,h),association="MEMBER")],[approve,comment(p.approval_line(m,h,"REVOKE"),i=2)]):
            expect_reject(lambda:decision(comments))
        assert decision([approve,comment(p.approval_line(m,h,"REVOKE"),i=2),comment(p.approval_line(m,h),i=3)])=="fixture"
        print(json.dumps({"status":"PASS","real_report_hashes":True,"deterministic":True,"official_card_validation":True,"negative_input_cases":8,"approval_rejection_cases":6,"reapproval":True,"network_writes":0,"scope":"real historical data; simulated approval; no new publication"}))
if __name__=="__main__":main(Path(sys.argv[1]))
