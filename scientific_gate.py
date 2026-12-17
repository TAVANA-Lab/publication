#!/usr/bin/env python3
"""Scientific evidence admission. Structural and traceability checks, not scientific peer review."""
import json,re,math
from pathlib import Path
from datetime import datetime
from prepare_release import check,sha

SCHEMA="tavana-reproducibility/v1"
BAD={"unknown","n/a","na","none","not measured","not recorded","not established","tbd","todo","placeholder","unspecified","null","pending","-","نامشخص","ثبت نشده","نامعلوم"}
def text(v,label):
    check(isinstance(v,str) and v.strip() and v.strip().lower() not in BAD and "REPLACE" not in v and not v.strip().startswith("<"),"scientific gate: missing "+label)
    return v
def integer(v,label,minimum=1):
    check(type(v) is int and v>=minimum,"scientific gate: invalid "+label)
def fields(d,keys,label):
    check(isinstance(d,dict),"scientific gate: missing "+label)
    for k in keys:text(d.get(k),label+"."+k)
def stamp(v,label):
    try:
        dt=datetime.fromisoformat(v.replace("Z","+00:00"))
        check(dt.tzinfo is not None,"scientific gate: timezone required "+label)
        return dt
    except (ValueError,TypeError,AttributeError):raise ValueError("scientific gate: invalid timestamp "+label)
def finite(v):return type(v) in (int,float) and math.isfinite(v)
def validate_science(m,bundle):
    if m.get('scientific_contract')=='tavana-tokenizer-retrospective/v1':
        from tokenizer_gate import validate_tokenizer
        return validate_tokenizer(m,bundle)
    if m.get('scientific_contract')=='tavana-workflow-retrospective/v1':
        from workflow_gate import validate_workflow
        return validate_workflow(m,bundle)
    if m.get('scientific_contract')=='tavana-retrospective/v1':
        from retrospective_gate import validate_retrospective
        return validate_retrospective(m,bundle)
    bundle=Path(bundle)
    check(m.get("scientific_contract")==SCHEMA,"scientific gate: contract required")
    declared={a["path"]:a["sha256"] for a in m["artifacts"]}
    def artifact(p,label):
        text(p,label)
        check(p in declared and (bundle/p).is_file() and sha(bundle/p)==declared[p],"scientific gate: missing or mismatched artifact "+label)
        return bundle/p
    p=artifact("reproducibility.json","reproducibility manifest")
    d=json.loads(p.read_bytes())
    check(d.get("schema")==SCHEMA,"scientific gate: schema mismatch")
    check(d.get("study_type") in ("inference","training","mixed"),"scientific gate: experimental study type required")
    check(m.get("evidence") in ("E1","E2","E3"),"scientific gate: experimental evidence level required")
    for lang in ("en","fa"):
        artifact("reproduce-"+lang+".md","reproduction instructions")
    fields(d.get("design"),("research_question","hypothesis_or_objective","baseline_and_comparators","controlled_variables","sampling_and_splits","inclusion_exclusion","acceptance_criteria","uncertainty_method","limitations"),"design")
    check(isinstance(d.get("references"),list) and d["references"],"scientific gate: references required")
    for ref in d["references"]:
        fields(ref,("title","url","version_or_date"),"reference")
        check(ref["url"].startswith("https://"),"scientific gate: reference URL")
    metrics=d.get("metrics")
    check(isinstance(metrics,dict) and metrics,"scientific gate: metric definitions required")
    for k,v in metrics.items():text(k,"metric name");fields(v,("unit","definition","aggregation","measurement_boundary"),"metric "+k)
    runs=d.get("runs")
    check(isinstance(runs,list) and runs,"scientific gate: per-run manifests required")
    seen=set()
    for r in runs:
        fields(r,("run_id","comparison_group","method","command","working_directory_public","environment_provenance"),"run")
        rid=r["run_id"];check(rid not in seen,"scientific gate: duplicate run ID");seen.add(rid)
        start=stamp(r.get("started_at"),"start");end=stamp(r.get("ended_at"),"end")
        check(start<=end,"scientific gate: invalid run interval")
        check(r.get("phase") in ("inference","training"),"scientific gate: phase required")
        check(d["study_type"]=="mixed" or r["phase"]==d["study_type"],"scientific gate: phase mismatch")
        hw=r.get("hardware")
        fields(hw,("cpu_model","cpu_topology","memory_topology","accelerator_configuration","storage_configuration","virtualization","power_and_affinity_policy"),"hardware")
        for k in ("physical_cores","logical_cpus","ram_bytes"):integer(hw.get(k),"hardware."+k)
        sw=r.get("software")
        fields(sw,("os_version","runtime_name","runtime_version","python_or_compiler","backend_and_build","dependency_lock"),"software")
        artifact(sw["dependency_lock"],"dependency lock")
        model=r.get("model")
        fields(model,("id","revision","precision","quantization","tokenizer_revision","chat_template"),"model")
        for key in ("revision","tokenizer_revision"):check(re.fullmatch(r"[a-fA-F0-9]{40}|[a-fA-F0-9]{64}",model[key]),"scientific gate: immutable model/tokenizer identity required")
        artifact(model["chat_template"],"chat template")
        cfg=r.get("configuration")
        fields(cfg,("device_mapping","batching","seed_policy"),"configuration")
        for k in ("threads","context_tokens","batch_size"):integer(cfg.get(k),"configuration."+k)
        check(isinstance(cfg.get("parameters"),dict) and cfg["parameters"],"scientific gate: effective parameters required")
        if r["phase"]=="inference":
            for k in ("max_output_tokens","concurrency"):integer(cfg.get(k),"configuration."+k)
            fields(cfg,("sampling","cache_and_warmup_policy","request_transport"),"inference configuration")
            required_metrics={"decode_tps","effective_tps","wall_s","correctness"}
        else:
            fields(cfg,("optimizer","scheduler","precision_policy","gradient_accumulation_policy"),"training configuration")
            for k in ("steps","gradient_accumulation_steps"):integer(cfg.get(k),"configuration."+k)
            required_metrics={"training_tokens","step_s","loss"}
        check(required_metrics<=metrics.keys(),"scientific gate: core metric definitions absent")
        links=r.get("artifacts")
        check(isinstance(links,dict),"scientific gate: run artifact references absent")
        for k in ("environment_capture","effective_config","runner_code","input_data","results"):
            artifact(links.get(k),rid+"."+k)
        # Bind the actual recorded environment/config to their structured assertions, not a hash alone.
        env=json.loads(artifact(links["environment_capture"],"environment capture").read_bytes())
        check(env.get("run_id")==rid and env.get("hardware")==hw and env.get("software")==sw,"scientific gate: environment record does not match run")
        check(stamp(env.get("captured_at"),"environment capture")<=end,"scientific gate: post-run capture is not contemporaneous evidence")
        config=json.loads(artifact(links["effective_config"],"effective config").read_bytes())
        check(config.get("run_id")==rid and config.get("configuration")==cfg and config.get("model")==model,"scientific gate: effective config does not match run")
        integer(r.get("sample_count"),"sample count")
        integer(r.get("warmup_count"),"warmup count",0)
        data=artifact(links["results"],"sample results")
        rows=[json.loads(line) for line in data.read_text(encoding="utf-8").splitlines() if line.strip()]
        check(len(rows)==r["sample_count"],"scientific gate: sample count mismatch")
        ids=set()
        for row in rows:
            check(row.get("run_id")==rid,"scientific gate: unbound result")
            sample=text(row.get("sample_id"),"sample id")
            check(sample not in ids,"scientific gate: duplicate sample");ids.add(sample)
            check(row.get("status") in ("completed","failed","timeout","invalid"),"scientific gate: result status absent")
            values=row.get("metrics")
            check(isinstance(values,dict) and all(k in metrics and finite(v) for k,v in values.items()),"scientific gate: undefined/nonfinite metric")
            if row["status"]=="completed":check(required_metrics<=values.keys(),"scientific gate: completed row missing core metric")
            else:text(row.get("failure_reason"),"failed sample reason")
        check(any(row["status"]=="completed" for row in rows) or r.get("all_failed_explanation"),"scientific gate: no completed samples or documented all-failure run")
    if m["evidence"]=="E3":
        from collections import Counter
        check(all(n>=2 for n in Counter(r["comparison_group"] for r in runs).values()),"scientific gate: E3 requires repeated runs per comparison group")
        check(stamp(d.get("criteria_frozen_at"),"criteria freeze")<=min(stamp(r["started_at"],"start") for r in runs),"scientific gate: E3 criteria must precede runs")
    review=d.get("review")
    fields(review,("reviewer","review_date","scientific_assessment","artifact_access_assessment","translation_assessment"),"review")
    check(review.get("decision")=="PASS","scientific gate: review not accepted")
    return {"status":"STRUCTURE_AND_TRACEABILITY_PASS","runs":len(runs),"schema":SCHEMA,"independent_reproduction":"not established by validator"}
