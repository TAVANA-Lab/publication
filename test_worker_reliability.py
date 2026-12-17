import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import queue_worker as w
class Worker(unittest.TestCase):
 def test_retry(self):
  with patch.object(w.time,"sleep"),patch.object(w.os,"replace",side_effect=[PermissionError(),None]) as f:
   w.retry_io(lambda:w.os.replace("a","b"));self.assertEqual(f.call_count,2)
 def test_retry_exhausted(self):
  with patch.object(w.time,"sleep"),patch.object(w.os,"replace",side_effect=PermissionError()) as f:
   with self.assertRaises(PermissionError):w.retry_io(lambda:w.os.replace("a","b"))
   self.assertEqual(f.call_count,4)
 def test_receipt_binding(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);c=p/"TR-999-v0.1";c.mkdir();(c/"READY").write_text("READY");h="a"*64
   fp=w.fingerprint(c);r=p/(c.name+"-"+h+".json")
   obj={"id":"TR-999","version":"0.1","status":"PUBLISHED_VERIFIED","approval_sha256":h}
   w.save(r,obj);self.assertIsNone(w.completed_receipt(p,c,fp))
   obj["candidate_fingerprint"]=fp;w.save(r,obj);self.assertEqual(w.completed_receipt(p,c,fp),r)
   (c/"READY").write_text("changed");self.assertIsNone(w.completed_receipt(p,c,w.fingerprint(c)))
 def test_error_receipt_history(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);c=p/"TR-999-v0.1";r=p/(c.name+"-error.json")
   w.save(r,w.safe_error(PermissionError(13,"private path"),"build"));w.resolve_old_error(p,c)
   import json
   x=json.loads(r.read_bytes());self.assertEqual(x["status"],"RESOLVED");self.assertEqual(x["previous_error"]["phase"],"build");self.assertNotIn("private path",r.read_text())
if __name__=="__main__":unittest.main()
