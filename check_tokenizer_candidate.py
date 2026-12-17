"""Offline verification of a private, reviewed aggregate tokenizer candidate."""
import copy,json,tempfile,shutil,sys
from pathlib import Path
from prepare_release import sha
from release_pipeline import build,approval_line
from scientific_gate import validate_science
from publication_privacy import validate_public_privacy
def main(candidate):
 with tempfile.TemporaryDirectory() as t:
  m,s,b,card,identity,h=build(candidate,Path(t))
  assert validate_science(m,b)["distinct_artifacts"]==5
  assert validate_public_privacy(b,s,card)["status"]=="PUBLIC_ALIAS_SCAN_PASS"
  assert approval_line(m,h).endswith(" contract:tavana-tokenizer-retrospective/v1")
  def negative(label,mutation=None,manifest=None):
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/"bundle";shutil.copytree(b,p);mm=copy.deepcopy(m)
    if mutation:
     n,fn=mutation;path=p/n
     if n.endswith(".jsonl"):
      obj=[json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
      fn(obj);path.write_bytes("".join(json.dumps(x)+"\n" for x in obj).encode())
     else:
      obj=json.loads(path.read_bytes());fn(obj);path.write_bytes(json.dumps(obj).encode())
     next(x for x in mm["artifacts"] if x["path"]==n)["sha256"]=sha(path)
    if manifest:manifest(mm)
    try:validate_science(mm,p)
    except ValueError:print(label,"PASS_REJECTED")
    else:raise AssertionError(label+" accepted")
  negative("E3",manifest=lambda m:m.update(evidence="E3"))
  negative("semantic_quality",("tokenizer-retrospective.json",lambda d:d.update(semantic_quality_measured=True)))
  negative("raw_corpus_distribution",("tokenizer-retrospective.json",lambda d:d.update(raw_corpus_distributed=True)))
  negative("fake_cpu",("environment.json",lambda d:d.update(cpu_model="unknown CPU presented as measured")))
  negative("false_repetition",("observations.jsonl",lambda d:d[4].update(model_sha256="b"*64)))
  negative("wrong_token_count",("observations.jsonl",lambda d:d[0].update(total_tokens=999)))
  negative("wrong_embedding_params",("observations.jsonl",lambda d:d[4].update(embedding_params_832=100)))
  negative("missing_transport",("observations.jsonl",lambda d:d[0].update(transport=None)))
  print("TOKENIZER_ADMISSION_8_NEGATIVE_CASES_PASS")
if __name__=="__main__":main(Path(sys.argv[1]))
