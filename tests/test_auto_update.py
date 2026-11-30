import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import hashlib
import anyconnector as ac

class AutoUpdateTests(unittest.TestCase):
    def test_default_off_and_persistence(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(ac, "settings_path", return_value=Path(temp) / "settings.json"):
                self.assertFalse(ac.load_settings()["auto_update"])
                ac.save_auto_update(True)
                self.assertTrue(ac.load_settings()["auto_update"])
                ac.save_auto_update(False)
                self.assertFalse(ac.load_settings()["auto_update"])
                ac.settings_path().write_text('{"auto_update":"true"}')
                self.assertFalse(ac.load_settings()["auto_update"])

    def test_default_does_not_contact_github(self):
        with patch.object(ac, "load_settings", return_value={"auto_update":False}), patch.object(ac, "latest_release") as release:
            self.assertFalse(ac.automatic_startup_update())
            release.assert_not_called()

    def test_scope_policy(self):
        with patch.object(ac.platform, "system", return_value="Linux"):
            self.assertTrue(ac.automatic_application_supported({"scope":"user","process_elevated":False}))
            for info in ({"scope":"system","process_elevated":True},
                         {"scope":"user","process_elevated":True},
                         {"scope":"unknown","process_elevated":False}):
                self.assertFalse(ac.automatic_application_supported(info))

    def test_atomic_install_and_digest_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "installed"
            package = Path(temp) / "download"
            target.write_bytes(b"old")
            package.write_bytes(b"new")
            with self.assertRaises(ValueError):
                ac.install_user_binary(package,target,"0"*64)
            self.assertEqual(target.read_bytes(),b"old")
            ac.install_user_binary(package,target,hashlib.sha256(b"new").hexdigest())
            self.assertEqual(target.read_bytes(),b"new")

if __name__ == "__main__":
    unittest.main()
