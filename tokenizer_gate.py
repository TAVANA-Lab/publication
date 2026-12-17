"""Bounded aggregate tokenizer retrospective. Does not run tokenizers."""
import json,re,math
from pathlib import Path
from prepare_release import check,sha
SCHEMA="tavana-tokenizer-retrospective/v1"
def digest(x):return isinstance(x,str) and bool(re.fullmatch(r"[a-f0-9]{64}",x))
def finite(x):return type(x) in (int,float) and math.isfinite(x)
def close(a,b):return finite(a) and finite(b) and math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10)
def validate_tokenizer(m,bundle):
    b=Path(bundle)
    check(m.get("scientific_contract")==SCHEMA and m.get("status")=="technical-report" and m.get("evidence")=="E1","tokenizer: bounded E1 only")
    expected={"configuration.json","environment.json","provenance.json","tokenizer-retrospective.json","observations.jsonl","report-fa.md","report-en.md","analyze.py"}
    declared={a["path"]:a["sha256"] for a in m["artifacts"]}
    check(set(declared)==expected,"tokenizer: aggregate-only package required")
    for n,h in declared.items():check((b/n).is_file() and sha(b/n)==h,"tokenizer: artifact hash")
    def read(n):return json.loads((b/n).read_bytes())
    d=read("tokenizer-retrospective.json");c=read("configuration.json");e=read("environment.json");p=read("provenance.json")
    check(d["schema"]==SCHEMA and all(d[k] is False for k in ("new_experiment","independent_reproduction","semantic_quality_measured","raw_corpus_distributed","tokenizer_artifacts_distributed")),"tokenizer: claim boundary")
    check(all(digest(c[k]) for k in ("corpus_sha256","unit_stream_sha256","diagnostic_sha256")),"tokenizer: corpus provenance")
    check(c["characters"]==sum(x["actual_chars"] for x in c["composition"].values()) and c["records"]==sum(x["records"] for x in c["composition"].values()),"tokenizer: corpus composition")
    counts=c["category_counts"];chars=c["category_chars"]
    check(set(counts)==set(chars) and all(type(v) is int and v>0 for v in list(counts.values())+list(chars.values())),"tokenizer: categories")
    n=c["diagnostic_records"];length=c["diagnostic_chars"]
    check(n==sum(counts.values())==85 and length==sum(chars.values())==7535,"tokenizer: diagnostic totals")
    check(e["sentencepiece_version"]=="0.2.2" and e["cpu_model"] is None and e["ram_bytes"] is None and e["tokenizers_version"] is None and e["python_version"] is None,"tokenizer: exact environment not recovered")
    check(p["source_revision"]==m["source_revision"] and p["diagnostic_sha256_verified"] is True and p["original_tokenizers_available"] is False and p["original_corpus_available"] is False,"tokenizer: provenance boundary")
    sources={x["id"]:x["sha256"] for x in p["sources"]}
    check(len(sources)==len(p["sources"])==10 and all(digest(x) for x in sources.values()) and sources[8]==c["diagnostic_sha256"],"tokenizer: source hashes")
    rows=[json.loads(x) for x in (b/"observations.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    keys=[("algorithm","ap-a-sp-bpe"),("algorithm","ap-b-sp-unigram"),("algorithm","ap-c-bytelevel-bpe"),("vocabulary","32000"),("vocabulary","48000"),("vocabulary","64000")]
    check(len(rows)==d["observation_count"]==len(p["row_links"])==6 and [(x["group"],x["candidate"]) for x in rows]==keys,"tokenizer: row identity")
    for i,(r,l) in enumerate(zip(rows,p["row_links"])):
        check((l["group"],l["candidate"])==keys[i] and l["sources"]==([1,2,3] if i<3 else [4,5]),"tokenizer: row source link")
        check(r["vocab"]==([48000]*3+[32000,48000,64000])[i] and digest(r["model_sha256"]) and r["embedding_params_832"]==r["vocab"]*832,"tokenizer: artifact and embedding cost")
        check(all(finite(r[k]) and r[k]>0 for k in ("train_seconds","peak_rss_bytes","model_bytes")),"tokenizer: invalid recorded resource metrics")
        o=r["overall"]
        check(o["n"]==n and o["roundtrip_exact_rate"]==1 and o["unk_rate"]==0 and type(r["total_tokens"]) is int and r["total_tokens"]>0,"tokenizer: recorded hard gate")
        check(close(o["mean_tokens"]*n,r["total_tokens"]) and close(o["tokens_per_char"],r["total_tokens"]/length),"tokenizer: overall arithmetic")
        check(set(r["categories"])==set(counts),"tokenizer: missing category")
        subtotal=0
        for k,v in r["categories"].items():
            t=round(v["mean_tokens"]*v["n"])
            check(v["n"]==counts[k] and v["roundtrip_exact_rate"]==1 and v["unk_rate"]==0 and close(v["mean_tokens"]*v["n"],t) and close(v["tokens_per_char"],t/chars[k]),"tokenizer: category arithmetic")
            subtotal+=t
        check(subtotal==r["total_tokens"],"tokenizer: category sum")
        if i<3:check(r["transport"]=={"n":68,"pass":68,"fail":0,"failures":[]},"tokenizer: transport record")
        else:check(r["transport"] is None,"tokenizer: unmeasured transport")
    check(rows[0]["model_sha256"]==rows[4]["model_sha256"] and rows[0]["total_tokens"]==rows[4]["total_tokens"] and len({x["model_sha256"] for x in rows})==d["distinct_artifacts"]==5,"tokenizer: 48K reuse")
    for lang,label in (("en","Retrospective tokenizer evidence report"),("fa","گزارش گذشته‌نگر شواهد Tokenizer")):
        check(label in (b/("report-"+lang+".md")).read_text(encoding="utf-8"),"tokenizer: retrospective label")
    return {"status":"RETROSPECTIVE_TOKENIZER_STRUCTURE_PASS","rows":len(rows),"distinct_artifacts":5,"independent_reproduction":False}
