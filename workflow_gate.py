"""Admission for historical synthetic workflow qualification, not model quality."""
import json,re,math
from pathlib import Path
from prepare_release import check,sha
SCHEMA="tavana-workflow-retrospective/v1"
def digest(x):return isinstance(x,str) and bool(re.fullmatch(r"[a-f0-9]{64}",x))
def validate_workflow(m,bundle):
 b=Path(bundle);check(m.get("scientific_contract")==SCHEMA and m.get("evidence")=="E1" and m.get("status")=="technical-report","workflow: E1 technical report only")
 declared={a["path"]:a["sha256"] for a in m["artifacts"]}
 def file(n):
  check(n in declared and (b/n).is_file() and sha(b/n)==declared[n],"workflow: missing/hash mismatch "+n)
  return b/n
 def read(n):return json.loads(file(n).read_bytes())
 d=read("workflow.json")
 check(d.get("schema")==SCHEMA and d.get("new_experiment") is False and d.get("independent_reproduction") is False and d.get("real_model_training") is False and d.get("production_qualified") is False,"workflow: historical synthetic boundary")
 gaps=d.get("limitations",{})
 check(all(isinstance(gaps.get(k),str) and len(gaps[k])>=16 for k in ("environment","timestamps","training_runtime","quality","performance","source_access","replication")),"workflow: missing limitations")
 e=read("environment.json");c=read("configuration.json");t=c["training"];v=c["two_target"]
 check(e.get("compute_profile")=="Compute-C" and e.get("baseline_date") and e.get("baseline_scope") and e.get("cpu_model") and e.get("guest_logical_cpus")>0 and e.get("training_runtime_lock") is None and re.fullmatch(r"[a-f0-9]{40}",e["granite_build_source_sha"]),"workflow: environment provenance")
 check(c["fixture"].startswith("random FP32") and t["method"]=="LoRA" and t["max_steps"]==2 and t["num_examples"]==2 and v["gpu"] is False and v["adapter_binding"] is True,"workflow: fixture config")
 check(all(digest(s["official_python_sha256"]) and digest(s["local_bootstrap_sha256"]) for s in v["vendor_step_hashes"].values()),"workflow: step hashes")
 fixture=read("fixture.json");check(len(fixture["examples"])==t["num_examples"] and all(len(x["messages"])==2 and [m["role"] for m in x["messages"]]==["user","assistant"] and all(m["content"] for m in x["messages"]) for x in fixture["examples"]),"workflow: fixture examples")
 p=read("provenance.json");hs=p["source_sha256"]
 check(p["source_count"]==len(hs) and len(hs)>=4 and all(digest(x) for x in hs) and re.fullmatch(r"[a-f0-9]{40}",p["source_revision"]),"workflow: provenance")
 rows=[json.loads(l) for l in file("observations.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
 link=read("source-linkage.json")
 check(len(rows)==len(link)==d["observation_count"]==9,"workflow: record count")
 expected={"GRN-BUILD-001","GRN-BUILD-002","GRN-BUILD-002-v2","GRN-BUILD-003","GRN-BUILD-004","direct-vendor-synthetic","two-target-first-attempt","two-target-recovery","fm-tune-dependency-resolution"}
 r={x["stage"]:x for x in rows}
 check(set(r)==expected and len(r)==len(rows),"workflow: stage set")
 for x,y in zip(rows,link):
  check(x["stage"]==y["stage"] and y["source_sha256"] in hs and isinstance(y["source_field"],str) and y["source_field"],"workflow: source link")
 for k in ("GRN-BUILD-001","GRN-BUILD-002","GRN-BUILD-002-v2","GRN-BUILD-003","GRN-BUILD-004"):
  check(digest(r[k]["script_sha256"]) and digest(r[k]["log_sha256"]),"workflow: attempt hashes")
 check(r["GRN-BUILD-001"]["result"].startswith("FAIL") and r["GRN-BUILD-002"]["result"].startswith("FAIL"),"workflow: negative attempts missing")
 a=r["direct-vendor-synthetic"];z=r["two-target-recovery"];f=r["fm-tune-dependency-resolution"]
 check(a["result"]=="PASS_VENDOR_DIRECT_SYNTHETIC_STEP" and digest(a["base_sha256"]) and digest(a["adapter_sha256"]) and a["training_tokens"] is None and a["effective_training_tps"] is None,"workflow: no invented training throughput")
 check(all(type(a[k]) in (int,float) and math.isfinite(a[k]) and a[k]>=0 for k in ("loss","recorded_elapsed_s")),"workflow: invalid recorded metrics")
 check(r["two-target-first-attempt"]["result"]=="PENDING_AFTER_OBSERVER_FAILURE" and r["two-target-first-attempt"]["error"],"workflow: failed attempt required")
 check(z["result"]=="SUCCESS" and z["targets"]==[["finetune","SUCCESS"],["inference","SUCCESS"]] and z["adapter_used"] is True and z["adapter_sha256"]==a["adapter_sha256"],"workflow: adapter binding")
 check(set(z["responses"])=={"target","control"} and all(x["response"]=="" for x in z["responses"].values()) and z["learning_quality_pass"] is False,"workflow: empty outputs are not a quality pass")
 check(f["result"]=="PASS_RESOLUTION_ONLY_INSTALL_NOT_STARTED" and type(f["package_count"]) is int and f["package_count"]>0 and isinstance(f["blocked_gpu_packages"],list),"workflow: resolution is not installation")
 for lang in ("en","fa"):
  report=file("report-"+lang+".md").read_text(encoding="utf-8")
  check(("Retrospective workflow evidence report" if lang=="en" else "\u06af\u0632\u0627\u0631\u0634 \u06af\u0630\u0634\u062a\u0647\u200c\u0646\u06af\u0631") in report,"workflow: label absent")
  file("analysis-"+lang+".md")
 file("analyze.py")
 return {"status":"RETROSPECTIVE_WORKFLOW_STRUCTURE_PASS","records":len(rows),"learning_quality_pass":False,"independent_reproduction":False}
