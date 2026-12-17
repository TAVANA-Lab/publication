import tempfile,json,hashlib,unittest
from pathlib import Path
from retrospective_gate import validate_retrospective,summarize,SCHEMA
from scientific_gate import validate_science
from release_pipeline import approval_line
from prepare_release import sha
class Retro(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.p=Path(self.t.name)
  h="a"*64;prompt="fixture"
  self.rows=[dict(group="g",rep=i,valid=True,warmup=False,prompt_n=786,predicted_n=96,cache_n=0,wall_s=12+i,decode_tps=8.0,prefill_tps=30.0,effective_tps=96/(12+i)) for i in range(3)]
  self.links=[dict(group="g",rep=i,protocol_valid=True,source_log_sha256=h) for i in range(3)]
  self.d=dict(schema=SCHEMA,new_experiment=False,independent_reproduction=False,semantic_correctness_measured=False,review="SOURCE_LINKAGE_AND_NUMERICAL_DESK_REVIEW",environment_artifact="environment.json",configuration_artifact="configurations.json",observation_count=3,warmup_count=0,measured_valid_count=3,paired_cache=False,limitations={k:"synthetic missing detail disclosed" for k in ("timestamps","environment","model_identity","data_selection","semantic_quality","statistics","replication","source_access")})
  self.m=dict(scientific_contract=SCHEMA,id="TR-999",version="0.1",status="technical-report",evidence="E1")
  self.write("environment.json",{"compute_profile":"Compute-A","cpu_model":"fixture","guest_logical_cpus":4})
  self.write("configurations.json",[{"group":"g","threads":4}])
  h2=hashlib.sha256(prompt.encode()).hexdigest()
  self.write("input.json",{"prompt":prompt,"sha256":h2})
  self.write("provenance.json",{"input_sha256":h2,"source_hashes_verified":[h],"archived_original_runner_sha256":[h]})
  for name,body in [("report-en.md","Retrospective evidence report"),("report-fa.md","\u06af\u0632\u0627\u0631\u0634 \u06af\u0630\u0634\u062a\u0647\u200c\u0646\u06af\u0631"),("analysis-en.md","offline"),("analysis-fa.md","fixture"),("analyze.py","pass")]:
   (self.p/name).write_text(body,encoding="utf-8")
  self.analysis=None
 def tearDown(self):self.t.cleanup()
 def write(self,n,x):(self.p/n).write_text(json.dumps(x),encoding="utf-8")
 def run_gate(self):
  self.write("retrospective.json",self.d);self.write("source-linkage.json",self.links)
  (self.p/"observations.jsonl").write_text("\n".join(json.dumps(x) for x in self.rows),encoding="utf-8")
  self.write("analysis.json",summarize(self.rows) if self.analysis is None else self.analysis)
  self.m["artifacts"]=[dict(path=x.name,sha256=sha(x)) for x in self.p.iterdir()]
  return validate_science(self.m,self.p)
 def test_pass(self):self.assertEqual(self.run_gate()["observations"],3)
 def test_false_reproduction(self):
  self.d["independent_reproduction"]=True
  with self.assertRaises(ValueError):self.run_gate()
 def test_e3(self):
  self.m["evidence"]="E3"
  with self.assertRaises(ValueError):self.run_gate()
 def test_missing_limit(self):
  del self.d["limitations"]["environment"]
  with self.assertRaises(ValueError):self.run_gate()
 def test_bad_link(self):
  self.links[0]["rep"]=9
  with self.assertRaises(ValueError):self.run_gate()
 def test_bad_metric(self):
  self.rows[0]["effective_tps"]+=1
  with self.assertRaises(ValueError):self.run_gate()
 def test_bad_summary(self):
  self.analysis=summarize(self.rows);self.analysis["g"]["decode_tps"]["median"]=999
  with self.assertRaises(ValueError):self.run_gate()
 def test_duplicate(self):
  self.rows[1]=dict(self.rows[0]);self.links[1]=dict(self.links[0])
  with self.assertRaises(ValueError):self.run_gate()
 def test_explicit_approval(self):
  line=approval_line(self.m,"a"*64)
  self.assertTrue(line.endswith(" contract:tavana-retrospective/v1"))
  self.assertNotEqual(line,approval_line({"id":"TR-999","version":"0.1"},"a"*64))
if __name__=="__main__":unittest.main()
