"""Fail-closed review of public experimental text artifacts.
Restricted aliases are supplied by the private deployment, never committed here.
This is a deterministic check, not a complete disclosure or rights review.
"""
import json,os,re,unicodedata
from pathlib import Path
from prepare_release import check
def canonical(s):
    return "".join(c for c in unicodedata.normalize("NFKC",s).casefold() if c.isalnum())
def validate_public_privacy(bundle,spec,card,*,policy_path=None):
    if policy_path is None:
        policy_path=os.environ.get("TAVANA_PRIVACY_POLICY") or str(Path.home()/".tavana"/"publication-privacy.json")
    p=Path(policy_path)
    check(p.is_file(),"private publication privacy policy missing")
    policy=json.loads(p.read_bytes())
    check(policy.get("schema")=="tavana-public-privacy/v1","invalid privacy policy schema")
    aliases=policy.get("restricted_aliases")
    check(isinstance(aliases,list) and len(aliases)>0 and all(isinstance(a,str) and len(canonical(a))>=4 for a in aliases),"invalid private alias policy")
    forbidden={canonical(a) for a in aliases}
    def inspect(value,label):
        normalized=canonical(value)
        check(not any(a in normalized for a in forbidden),"public privacy: restricted alias in "+label)
    bundle=Path(bundle)
    inspect(json.dumps(spec,ensure_ascii=False),"card specification")
    inspect(str(card),"generated card")
    n=0
    for f in bundle.rglob("*"):
        if not f.is_file():continue
        rel=f.relative_to(bundle).as_posix()
        inspect(rel,"artifact filename")
        # No opaque archives in the experimental text route; binary publishing
        # requires a separate content-specific privacy review implementation.
        try:
            content=f.read_bytes().decode("utf-8-sig",errors="strict")
        except UnicodeError:
            raise ValueError("public privacy: opaque artifact requires separate review")
        check("\x00" not in content,"public privacy: opaque artifact requires separate review")
        inspect(content,"artifact content")
        n+=1
    return {"status":"PUBLIC_ALIAS_SCAN_PASS","files":n,"scope":"text, filenames, card and manifest; not anonymity certification"}
