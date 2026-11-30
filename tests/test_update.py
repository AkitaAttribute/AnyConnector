import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import anyconnector as ac

class UpdateTests(unittest.TestCase):
    def fixture(self, digest):
        return {"tag_name":"v0.5.0","assets":[{"name":"test.pkg","digest":digest,
          "browser_download_url":"https://github.com/AkitaAttribute/AnyConnector/releases/download/v0.5.0/test.pkg"}]}

    def test_stage(self):
        payload = b"test package"
        digest = "sha256:" + hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(ac.Path, "home", return_value=Path(folder)), patch.object(ac.urllib.request,"urlopen",return_value=io.BytesIO(payload)):
                result = ac.stage_release(self.fixture(digest), "test.pkg")
                self.assertEqual(result["status"],"staged")
                self.assertEqual(Path(result["path"]).read_bytes(),payload)

    def test_wrong_digest(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(ac.Path, "home", return_value=Path(folder)), patch.object(ac.urllib.request,"urlopen",return_value=io.BytesIO(b"wrong")):
                with self.assertRaisesRegex(ValueError,"checksum mismatch"):
                    ac.stage_release(self.fixture("sha256:"+"0"*64), "test.pkg")
                self.assertFalse(list(Path(folder).rglob("*.pkg")))

if __name__ == "__main__":
    unittest.main()
