"""Offline regression against the prepared private workflow candidate; never publishes."""
import copy,json,tempfile,shutil,sys
from pathlib import Path
from prepare_release import sha
from release_pipeline import build,approval_line
from scientific_gate import validate_science
from publication_privacy import validate_public_privacy
def main(candidate):
 with tempfile.TemporaryDirectory() as t:
  root=Path(t);m,s,b,card,identity,h=build(candidate,root)
  assert validate_science(m,b)["records"]==9
  assert validate_public_privacy(b,s,card)["status"]=="PUBLIC_ALIAS_SCAN_PASS"
  assert approval_line(m,h).endswith(" contract:tavana-workflow-retrospective/v1")
  def negative(label,mutate=None,manifest=None):
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"bundle";shutil.copytree(b,p);mm=copy.deepcopy(m)
    if mutate:
     n,fn=mutate
     path=p/n
     if n.endswith(".jsonl"):
      obj=[json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
      fn(obj);path.write_bytes("".join(json.dumps(x)+"\n" for x in obj).encode())
     else:
      obj=json.loads(path.read_bytes());fn(obj);path.write_bytes(json.dumps(obj).encode())
     next(x for x in mm["artifacts"] if x["path"]==n)["sha256"]=sha(path)
    if manifest:manifest(mm)
    try:validate_science(mm,p)
    except ValueError:print(label,"PASS_REJECTED")
    else:raise AssertionError(label+" was accepted")
  negative("E3",manifest=lambda m:m.update(evidence="E3"))
  negative("actual_training",("workflow.json",lambda d:d.update(real_model_training=True)))
  negative("independent_reproduction",("workflow.json",lambda d:d.update(independent_reproduction=True)))
  negative("missing_source_link",("source-linkage.json",lambda d:d.pop()))
  negative("missing_failure",("observations.jsonl",lambda d:d[0].update(result="PASS")))
  negative("invented_throughput",("observations.jsonl",lambda d:d[5].update(effective_training_tps=100)))
  negative("false_learning_success",("observations.jsonl",lambda d:d[7].update(learning_quality_pass=True)))
  negative("adapter_mismatch",("observations.jsonl",lambda d:d[7].update(adapter_sha256="b"*64)))
  negative("false_installation",("observations.jsonl",lambda d:d[8].update(result="PASS_INSTALL")))
  print("WORKFLOW_ADMISSION_9_NEGATIVE_CASES_PASS")
if __name__=="__main__":main(Path(sys.argv[1]))
