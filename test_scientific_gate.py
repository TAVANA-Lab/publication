#!/usr/bin/env python3
import copy,json,tempfile,unittest
from pathlib import Path
from scientific_gate import validate_science,SCHEMA
from prepare_release import sha
class GateTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name)
        hw=dict(cpu_model="Fixture CPU",cpu_topology="1 socket",memory_topology="one channel",accelerator_configuration="CPU only; no accelerator",storage_configuration="fixture SSD",virtualization="bare metal",power_and_affinity_policy="fixed",physical_cores=4,logical_cpus=8,ram_bytes=16000000000)
        sw=dict(os_version="fixture OS 1",runtime_name="fixture runtime",runtime_version="1.0",python_or_compiler="Python 3.11",backend_and_build="CPU fixture",dependency_lock="lock.json")
        model=dict(id="fixture/model",revision="a"*40,precision="FP32",quantization="unquantized",tokenizer_revision="b"*40,chat_template="template.json")
        cfg=dict(device_mapping="CPU",batching="batch one",seed_policy="fixed 42",threads=4,context_tokens=128,batch_size=1,parameters={"temperature":0},max_output_tokens=16,concurrency=1,sampling="greedy",cache_and_warmup_policy="one warmup",request_transport="local process")
        run=dict(run_id="r1",comparison_group="g1",method="fixture inference",command="python runner.py",working_directory_public="bundle root",environment_provenance="synthetic test capture",started_at="2026-12-17T00:00:00Z",ended_at="2026-12-17T00:01:00Z",phase="inference",hardware=hw,software=sw,model=model,configuration=cfg,artifacts={"environment_capture":"env.json","effective_config":"config.json","runner_code":"runner.py","input_data":"input.jsonl","results":"results.jsonl"},sample_count=2,warmup_count=1)
        self.d={"schema":SCHEMA,"study_type":"inference","design":{k:"fixture details" for k in ("research_question","hypothesis_or_objective","baseline_and_comparators","controlled_variables","sampling_and_splits","inclusion_exclusion","acceptance_criteria","uncertainty_method","limitations")},"references":[{"title":"fixture source","url":"https://example.org/source","version_or_date":"v1"}],"metrics":{k:dict(unit="fixture unit",definition="fixture definition",aggregation="per sample",measurement_boundary="fixture scope") for k in ("decode_tps","effective_tps","wall_s","correctness")},"runs":[run],"review":{**{k:"fixture review" for k in ("reviewer","review_date","scientific_assessment","artifact_access_assessment","translation_assessment")},"decision":"PASS"}}
        self.m={"scientific_contract":SCHEMA,"evidence":"E1"}
        self.write("env.json",{"run_id":"r1","captured_at":"2026-12-17T00:00:00Z","hardware":hw,"software":sw})
        self.write("config.json",{"run_id":"r1","configuration":cfg,"model":model})
        for p in ("lock.json","template.json","runner.py","input.jsonl","reproduce-fa.md","reproduce-en.md"):(self.root/p).write_text("fixture, not research evidence",encoding="utf-8")
        self.rows=[dict(run_id="r1",sample_id="s1",status="completed",metrics=dict(decode_tps=5,effective_tps=3,wall_s=1,correctness=1)),dict(run_id="r1",sample_id="s2",status="timeout",metrics={},failure_reason="fixture timeout")]
    def tearDown(self):self.t.cleanup()
    def write(self,p,v):(self.root/p).write_text(json.dumps(v),encoding="utf-8")
    def check_gate(self):
        self.write("reproducibility.json",self.d)
        (self.root/"results.jsonl").write_text("\n".join(json.dumps(r) for r in self.rows),encoding="utf-8")
        self.m["artifacts"]=[{"path":p.name,"sha256":sha(p)} for p in self.root.iterdir() if p.is_file()]
        return validate_science(self.m,self.root)
    def test_complete_fixture(self):self.assertEqual(self.check_gate()["status"],"STRUCTURE_AND_TRACEABILITY_PASS")
    def test_missing_contract(self):
        self.m.pop("scientific_contract")
        with self.assertRaises(ValueError):self.check_gate()
    def test_unknown_cpu(self):
        self.d["runs"][0]["hardware"]["cpu_model"]="unknown"
        with self.assertRaises(ValueError):self.check_gate()
    def test_unknown_threads(self):
        self.d["runs"][0]["configuration"]["threads"]=None
        with self.assertRaises(ValueError):self.check_gate()
    def test_unpinned_model(self):
        self.d["runs"][0]["model"]["revision"]="main"
        with self.assertRaises(ValueError):self.check_gate()
    def test_missing_raw_row(self):
        self.rows.pop()
        with self.assertRaises(ValueError):self.check_gate()
    def test_missing_metric(self):
        self.rows[0]["metrics"].pop("effective_tps")
        with self.assertRaises(ValueError):self.check_gate()
    def test_wrong_env(self):
        self.d["runs"][0]["hardware"]["cpu_model"]="another CPU"
        with self.assertRaises(ValueError):self.check_gate()
    def test_unaccepted_review(self):
        self.d["review"]["decision"]="PENDING"
        with self.assertRaises(ValueError):self.check_gate()
    def test_e3_single_run(self):
        self.m["evidence"]="E3"
        with self.assertRaises(ValueError):self.check_gate()
    def test_missing_code(self):
        (self.root/"runner.py").unlink()
        with self.assertRaises(ValueError):self.check_gate()
    def test_missing_translation(self):
        (self.root/"reproduce-fa.md").unlink()
        with self.assertRaises(ValueError):self.check_gate()
    def test_post_run_capture(self):
        env=json.loads((self.root/"env.json").read_bytes());env["captured_at"]="2026-12-18T00:00:00Z";self.write("env.json",env)
        with self.assertRaises(ValueError):self.check_gate()
if __name__=="__main__":unittest.main()
