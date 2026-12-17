"""Admission for retrospective numerical research, not a reproducibility certificate."""
import hashlib,json,math,re,statistics
from pathlib import Path
from prepare_release import check,sha
SCHEMA="tavana-retrospective/v1"
KEYS=("decode_tps","prefill_tps","effective_tps","wall_s")
def stats(xs):
 return {"n":len(xs),"median":statistics.median(xs),"min":min(xs),"max":max(xs),"sample_sd":statistics.stdev(xs) if len(xs)>1 else None}
def summarize(rows):
 groups={}
 for r in rows:
  if r["valid"] and not r["warmup"]:groups.setdefault(r["group"],[]).append(r)
 return {g:{k:stats([r[k] for r in rr]) for k in KEYS} for g,rr in sorted(groups.items())}
def require_equal(a,b):
 if isinstance(a,dict):
  check(isinstance(b,dict) and set(a)==set(b),"retrospective: summary keys differ")
  for k in a:require_equal(a[k],b[k])
 elif a is None:check(b is None,"retrospective: summary null differs")
 else:check(type(b) in (float,int) and math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10),"retrospective: summary value differs")
def digest(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v)
def validate_retrospective(m,bundle):
 bundle=Path(bundle);check(m.get("scientific_contract")==SCHEMA,"retrospective: contract mismatch")
 check(m["status"]=="technical-report" and m["evidence"] in ("E1","E2"),"retrospective: no validated/E3 status")
 declared={a["path"]:a["sha256"] for a in m["artifacts"]}
 def artifact(n):
  check(n in declared and (bundle/n).is_file() and sha(bundle/n)==declared[n],"retrospective: missing/hash mismatch "+n)
  return bundle/n
 def read(n):return json.loads(artifact(n).read_bytes())
 d=read("retrospective.json")
 check(d.get("schema")==SCHEMA and d.get("new_experiment") is False and d.get("independent_reproduction") is False,"retrospective: historical-only declaration required")
 check(d.get("semantic_correctness_measured") is False,"retrospective: workload quality not assessed")
 check(d.get("review")=="SOURCE_LINKAGE_AND_NUMERICAL_DESK_REVIEW","retrospective: review boundary")
 gaps=d.get("limitations")
 check(isinstance(gaps,dict) and all(isinstance(gaps.get(k),str) and len(gaps[k])>=12 for k in ("timestamps","environment","model_identity","data_selection","semantic_quality","statistics","replication","source_access")),"retrospective: limitations incomplete")
 check(d.get("environment_artifact")=="environment.json" and d.get("configuration_artifact") in ("configuration.json","configurations.json"),"retrospective: environment and config required")
 e=read("environment.json");cfg=read(d["configuration_artifact"])
 check(e.get("compute_profile") in ("Compute-A","Compute-B","Compute-C","Compute-D") and isinstance(e.get("cpu_model"),str) and type(e.get("guest_logical_cpus")) is int,"retrospective: environment absent")
 check(isinstance(cfg,(dict,list)) and bool(cfg),"retrospective: configuration absent")
 p=read("input.json");check(isinstance(p.get("prompt"),str) and digest(p.get("sha256")) and hashlib.sha256(p["prompt"].encode()).hexdigest()==p["sha256"],"retrospective: prompt digest mismatch")
 prov=read("provenance.json")
 check(prov.get("input_sha256")==p["sha256"] and isinstance(prov.get("source_hashes_verified"),list) and prov["source_hashes_verified"] and all(digest(x) for x in prov["source_hashes_verified"]),"retrospective: source provenance absent")
 check(isinstance(prov.get("archived_original_runner_sha256"),list) and prov["archived_original_runner_sha256"] and all(digest(x) for x in prov["archived_original_runner_sha256"]),"retrospective: runner provenance absent")
 rows=[json.loads(l) for l in artifact("observations.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
 link=read("source-linkage.json")
 check(len(rows)==len(link)==d.get("observation_count") and len(rows)>0,"retrospective: source linkage count")
 seen=set()
 for r,l in zip(rows,link):
  check(isinstance(r.get("group"),str) and r["group"]==l.get("group"),"retrospective: source group mismatch")
  check(type(r.get("valid")) is bool and type(r.get("warmup")) is bool,"retrospective: row status required")
  if "source_sha256" in r:
   ident=r["source_sha256"];check(digest(ident) and ident==l.get("source_sha256"),"retrospective: source digest mismatch")
   check(r["warmup"]==l.get("warmup"),"retrospective: warmup mismatch")
  else:
   ident=(r["group"],r.get("rep"));check(type(r.get("rep")) is int and r["rep"]==l.get("rep") and digest(l.get("source_log_sha256")) and r["valid"]==l.get("protocol_valid"),"retrospective: raw log linkage mismatch")
  check(ident not in seen,"retrospective: duplicate observation");seen.add(ident)
  check(all(type(r.get(k)) is int and r[k]>=0 for k in ("prompt_n","predicted_n","cache_n")),"retrospective: token count")
  check(all(type(r.get(k)) in (float,int) and math.isfinite(r[k]) and r[k]>=0 for k in KEYS) and r["wall_s"]>0,"retrospective: invalid metric")
  check(math.isclose(r["effective_tps"],r["predicted_n"]/r["wall_s"],rel_tol=1e-10),"retrospective: effective rate mismatch")
  if r["valid"] and not r["warmup"]:check(r["predicted_n"]==96,"retrospective: fixed-token protocol mismatch")
 check(sum(r["warmup"] for r in rows)==d.get("warmup_count") and sum(r["valid"] and not r["warmup"] for r in rows)==d.get("measured_valid_count"),"retrospective: sample totals mismatch")
 require_equal(summarize(rows),read("analysis.json"))
 if d.get("paired_cache"):
  pairs=read("paired-cache.json");hashes=read("cache-output-verification.json")
  check(len(pairs)==len(hashes)==3,"retrospective: cache pair count")
  for p,h in zip(pairs,hashes):
   i=p["pair"];a=[r for r,l in zip(rows,link) if l.get("pair")==i]
   ll=[l for l in link if l.get("pair")==i]
   check(len(a)==len(ll)==2 and {r["group"] for r in a}=={"cache-off","cache-on"},"retrospective: cache group mismatch")
   off=next(r for r in a if r["group"]=="cache-off");on=next(r for r in a if r["group"]=="cache-on")
   check(digest(ll[0].get("output_sha256")) and ll[0]["output_sha256"]==ll[1].get("output_sha256") and h=={"pair":i,"output_hash_match":True},"retrospective: cache output identity")
   check(p["valid"] is True and p["same_content"] is True and math.isclose(p["cold_s"],off["wall_s"],rel_tol=1e-10) and math.isclose(p["warm_s"],on["wall_s"],rel_tol=1e-10) and math.isclose(p["reduction_pct"],100*(1-on["wall_s"]/off["wall_s"]),rel_tol=1e-10),"retrospective: cache numerical mismatch")
 for lang in ("en","fa"):
  report=artifact("report-"+lang+".md").read_text(encoding="utf-8")
  check(("Retrospective evidence report" if lang=="en" else "\u06af\u0632\u0627\u0631\u0634 \u06af\u0630\u0634\u062a\u0647\u200c\u0646\u06af\u0631") in report,"retrospective: report label required")
  artifact("analysis-"+lang+".md")
 artifact("analyze.py")
 return {"status":"RETROSPECTIVE_NUMERICAL_STRUCTURE_PASS","observations":len(rows),"independent_reproduction":False}
