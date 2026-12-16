#!/usr/bin/env python3
"""Local tests against the released TR-001 bundle and an explicitly synthetic model fixture."""
import copy,json,tempfile,sys
from pathlib import Path
from prepare_release import prepare,sha
from stage_hf import inspect_bundle
from huggingface_hub import DatasetCard,ModelCard

def main(real):
    spec={
      "repo_type":"dataset","repo_id":"TAVANA-Lab/TR-001-granite-knowledge-pilot",
      "license_status":"not-granted",
      "intended_use_en":"Inspect evidence of the published exploratory factual adaptation study; not an independent benchmark or general training corpus.",
      "intended_use_fa":"بررسی شواهد مطالعه مقدماتی تطبیق دانش؛ نه بنچمارک مستقل یا پیکره آموزشی عمومی.",
      "methods_en":"CPU-only Granite 4.0 H-1B, answer-only LoRA; 21 baseline probes, 11 post-adaptation probes, 12 training examples.",
      "methods_fa":"آموزش پاسخ‌محور LoRA روی Granite با CPU؛ ۲۱ پیش‌آزمون، ۱۱ پس‌آزمون و ۱۲ نمونه آموزش.",
      "provenance_en":"Pinned original Hugging Face revision 989d1af35187cb7f4c0bdb556022512312f8f214; research-authored prompts and attributed reference facts.",
      "provenance_fa":"نسخه تثبیت‌شده مجموعه اصلی؛ پرسش‌های پژوهشی و حقایق دارای ارجاع.",
      "evaluation_en":"Four selected facts recovered on eight probes; one previously correct control failed.",
      "evaluation_fa":"چهار مفهوم انتخاب‌شده در هشت پرسش بازیابی شدند؛ یک کنترل قبلاً صحیح ناموفق شد.",
      "limitations_en":"One seed, small sample, no independent replication, selected paraphrases are not untouched tests.",
      "limitations_fa":"یک بذر، نمونه کوچک، بدون تکرار مستقل؛ بازنویسی‌ها آزمون دست‌نخورده نیستند.",
      "configs":[{"config_name":"observations","data_files":[{"split":"baseline","path":"data/baseline.jsonl"},{"split":"post_adaptation","path":"data/post_adaptation.jsonl"}]},{"config_name":"adaptation","data_files":[{"split":"train","path":"data/adaptation.jsonl"}]}]
    }
    card,files=inspect_bundle(real,spec)
    assert isinstance(card,DatasetCard) and card.data.language==["fa","en"]
    assert len(card.data.configs)==2 and card.data.license is None
    assert str(card)==str(inspect_bundle(real,spec)[0])
    with tempfile.TemporaryDirectory() as t:
        root=Path(t);src=root/"src";src.mkdir()
        for name,content in [("report-en.md","Synthetic fixture only."),("report-fa.md","نمونه مصنوعی فقط برای آزمون."),("adapter.safetensors","NOT A REAL MODEL - synthetic test bytes")]:
            (src/name).write_text(content,encoding="utf-8")
        m={"schema_version":1,"id":"TR-999","version":"0.1","status":"pilot","evidence":"E1","title_en":"Synthetic test fixture","title_fa":"نمونه آزمایشی","date":"2026-12-16","authors":[{"name":"TAVANA AI Research"}],"url":"https://example.org/fixture","license_status":"not-granted","limitations_en":"Synthetic only","limitations_fa":"فقط مصنوعی","source_revision":"fixture","artifacts":[{"path":p.name,"sha256":sha(p)} for p in sorted(src.iterdir())]}
        (src/"manifest.json").write_text(json.dumps(m,ensure_ascii=False),encoding="utf-8")
        dest=root/"staged";prepare(src,dest)
        model={k:v for k,v in spec.items() if k!="configs"}
        model.update(repo_type="model",repo_id="TAVANA-Lab/synthetic-card-test",base_model="ibm-granite/granite-4.0-h-1b",base_revision="d18cca4c121edb87d022116d281ce212c9136f57")
        for k in model:
            if k.endswith("_en"):model[k]="Synthetic fixture only."
            if k.endswith("_fa"):model[k]="فقط نمونه مصنوعی."
        mc,_=inspect_bundle(dest,model)
        assert isinstance(mc,ModelCard) and mc.data.base_model==model["base_model"]
        # No real weights are represented by this fixture.
        rejected=0
        cases=[("repo_id","other-owner/test"),("base_revision","main"),("license_status","apache-2.0"),("limitations_fa","English only")]
        for k,v in cases:
            bad=copy.deepcopy(model);bad[k]=v
            try:inspect_bundle(dest,bad)
            except ValueError:rejected+=1
            else:raise AssertionError(k)
        (dest/"adapter.safetensors").write_bytes(b"tampered")
        try:inspect_bundle(dest,model)
        except ValueError:rejected+=1
        else:raise AssertionError("tampering accepted")
        print(json.dumps({"status":"PASS","real_dataset_card":True,"synthetic_model_card":True,"negative_tests":rejected,"real_bundle_files":len(files)+1,"deterministic":True}))
    # Official Hub card metadata validation, no repository writes.
    card.validate();print("HUB_DATASET_CARD_VALIDATION_PASS")
    mc.validate();print("HUB_MODEL_CARD_VALIDATION_PASS")

if __name__=="__main__":main(Path(sys.argv[1]))
