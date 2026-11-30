import unittest
from unittest.mock import patch
import anyconnector as ac

class ScopeTests(unittest.TestCase):
    def test_source(self):
        self.assertEqual(ac.detect_installation(frozen=False)["scope"], "source")

    def test_linux(self):
        self.assertEqual(ac.detect_installation("/home/alice/.local/bin/AnyConnector", "Linux", "/home/alice", {}, True)["scope"], "user")
        self.assertEqual(ac.detect_installation("/usr/local/bin/AnyConnector", "Linux", "/home/alice", {}, True)["scope"], "system")
        self.assertEqual(ac.detect_installation("/tmp/AnyConnector", "Linux", "/home/alice", {}, True)["scope"], "unknown")

    def test_windows(self):
        env = {"LOCALAPPDATA": r"C:\Users\Alice\AppData\Local", "ProgramFiles": r"C:\Program Files"}
        self.assertEqual(ac.detect_installation(r"C:\Users\Alice\AppData\Local\Programs\AnyConnector\AnyConnector.exe", "Windows", r"C:\Users\Alice", env, True)["scope"], "user")
        self.assertEqual(ac.detect_installation(r"C:\Program Files\AnyConnector\AnyConnector.exe", "Windows", r"C:\Users\Alice", env, True)["scope"], "system")

    def test_macos(self):
        self.assertEqual(ac.detect_installation("/Users/alice/.local/bin/AnyConnector", "Darwin", "/Users/alice", {}, True)["scope"], "user")
        self.assertEqual(ac.detect_installation("/usr/local/bin/AnyConnector", "Darwin", "/Users/alice", {}, True)["scope"], "system")

    def test_asset_selection(self):
        with patch.object(ac.platform, "system", return_value="Darwin"), patch.object(ac.platform, "machine", return_value="arm64"):
            self.assertEqual(ac.installer_name("user"), "AnyConnector-macos-arm64-user")
            self.assertEqual(ac.installer_name("system"), "AnyConnector-macos-arm64.pkg")

if __name__ == "__main__":
    unittest.main()
