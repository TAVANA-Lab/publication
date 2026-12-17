import unittest,tempfile,json
from pathlib import Path
from publication_privacy import validate_public_privacy
class PrivacyTests(unittest.TestCase):
 def setUp(self):
    self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name)
    self.bundle=self.root/"bundle";self.bundle.mkdir();self.policy=self.root/"policy.json"
    self.policy.write_text(json.dumps({"schema":"tavana-public-privacy/v1","restricted_aliases":["Internal-Node","SecretWorkstation"]}))
    (self.bundle/"report.md").write_text("Compute profile A: Xeon CPU, 50 virtual processors.")
 def tearDown(self):self.t.cleanup()
 def scan(self,spec=None,card="Public card"):return validate_public_privacy(self.bundle,spec or {},card,policy_path=self.policy)
 def test_clean(self):self.assertEqual(self.scan()["status"],"PUBLIC_ALIAS_SCAN_PASS")
 def test_case_separator(self):
    (self.bundle/"report.md").write_text("INTERNAL_node")
    with self.assertRaises(ValueError):self.scan()
 def test_filename(self):
    (self.bundle/"SecretWorkstation.json").write_text("{}")
    with self.assertRaises(ValueError):self.scan()
 def test_card(self):
    with self.assertRaises(ValueError):self.scan(card="Internal Node")
 def test_metadata(self):
    with self.assertRaises(ValueError):self.scan({"title":"INTERNALNODE"})
 def test_missing_policy(self):
    self.policy.unlink()
    with self.assertRaises(ValueError):self.scan()
 def test_binary(self):
    (self.bundle/"opaque.bin").write_bytes(b"\xff\x00")
    with self.assertRaises(ValueError):self.scan()
if __name__=="__main__":unittest.main()
