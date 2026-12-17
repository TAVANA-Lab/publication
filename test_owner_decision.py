import unittest,json
from unittest.mock import patch
import release_pipeline as p
class OwnerDecision(unittest.TestCase):
 def setUp(self):
  self.m={"id":"TR-999","version":"0.1","scientific_contract":"tavana-retrospective/v1"}
  self.h="a"*64;self.owner={"id":123,"login":"owner","type":"User"}
  self.issue={"state":"open","body":p.approval_line(self.m,self.h)}
  self.c={"id":10,"user":self.owner,"body":p.reaction_request_body(self.m,self.h),"created_at":"2026-12-17T00:00:00Z","updated_at":"2026-12-17T00:00:00Z","author_association":"OWNER","html_url":"fixture-request"}
  self.r={"id":11,"user":self.owner,"created_at":"2026-12-17T00:00:01Z","content":"+1"}
 def verify(self,comments=None,reactions=None,details=False):
  def cli(*a):
   return json.dumps([reactions if "/reactions?" in a[1] else comments])
  with patch.object(p,"private_repo",return_value=self.owner),patch.object(p,"gh",return_value=self.issue),patch.object(p,"ghcli",side_effect=cli):
   return p.verify_approval(self.m,self.h,1,details=details)
 def test_approval(self):
  d=self.verify([self.c],[self.r],True);self.assertEqual(d["reaction_id"],11);self.assertEqual(d["method"],"owner_reaction")
 def test_no_reaction(self):
  with self.assertRaises(ValueError):self.verify([self.c],[])
 def test_wrong_owner(self):
  with self.assertRaises(ValueError):self.verify([self.c],[dict(self.r,user={"id":999,"login":"other"})])
 def test_wrong_digest(self):
  with self.assertRaises(ValueError):self.verify([dict(self.c,body=p.reaction_request_body(self.m,"b"*64))],[self.r])
 def test_edited_request(self):
  with self.assertRaises(ValueError):self.verify([dict(self.c,updated_at="2026-12-17T00:00:02Z")],[self.r])
 def test_duplicate_request(self):
  with self.assertRaises(ValueError):self.verify([self.c,dict(self.c,id=20)],[self.r])
 def test_negative_reaction(self):
  with self.assertRaises(ValueError):self.verify([self.c],[self.r,dict(self.r,id=12,content="-1")])
 def test_early_reaction(self):
  with self.assertRaises(ValueError):self.verify([self.c],[dict(self.r,created_at="2026-12-16T00:00:00Z")])
 def test_explicit_revoke(self):
  c=dict(self.c,id=21,body=p.approval_line(self.m,self.h,"REVOKE"))
  with self.assertRaises(ValueError):self.verify([self.c,c],[self.r])
 def test_explicit_approval(self):
  c=dict(self.c,id=21,body=p.approval_line(self.m,self.h))
  self.assertEqual(self.verify([self.c,c],[],True)["method"],"owner_comment")
 def test_request_is_not_approval(self):
  with self.assertRaises(ValueError):self.verify([self.c],[])
 def test_revoked_no_new_request(self):
  c=dict(self.c,id=21,body=p.approval_line(self.m,self.h,"REVOKE"))
  with patch.object(p,"private_repo",return_value=self.owner),patch.object(p,"gh",return_value=self.issue) as api,patch.object(p,"ghcli",return_value=json.dumps([[c]])):
   self.assertIsNone(p.ensure_reaction_request(self.m,self.h,1))
   self.assertEqual(api.call_count,1)
 def test_create_request_only(self):
  calls=[]
  def api(*args,**kwargs):
   calls.append((args,kwargs))
   return self.c if kwargs else self.issue
  with patch.object(p,"private_repo",return_value=self.owner),patch.object(p,"gh",side_effect=api),patch.object(p,"ghcli",return_value="[[]]"):
   self.assertEqual(p.ensure_reaction_request(self.m,self.h,1),"fixture-request")
  self.assertEqual(len(calls),2);self.assertIn("/comments",calls[-1][0][0]);self.assertEqual(calls[-1][1]["payload"]["body"],self.c["body"])
  self.assertNotEqual(self.c["body"],p.approval_line(self.m,self.h))
if __name__=="__main__":unittest.main()
