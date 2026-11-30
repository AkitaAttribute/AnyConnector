import unittest
import tempfile
import base64
import sys
import time
from pathlib import Path
import anyconnector as ac

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old = ac.workspace
        ac.workspace = Path(self.temp.name).resolve()

    def tearDown(self):
        ac.workspace = self.old
        self.temp.cleanup()

    def test_transfer(self):
        ac.write_file("test.bin", "YWJj")
        ac.write_file("test.bin", "ZA==", offset=3)
        self.assertEqual(base64.b64decode(ac.read_file("test.bin")["data_base64"]), b"abcd")

    def test_boundary(self):
        with self.assertRaises(ValueError):
            ac.workspace_path("../outside")

    def test_unconfigured(self):
        with self.assertRaises(ValueError):
            ac.start_job("missing", [])

    def test_job(self):
        ac.programs["python"] = sys.executable
        job = ac.start_job("python", ["-c", "print('test output')"])["job_id"]
        try:
            for _ in range(100):
                result = ac.job_output(job)
                if not result["running"]:
                    break
                time.sleep(.05)
            self.assertEqual(result["exit_code"], 0)
            self.assertIn("test output", result["output"])
        finally:
            if not ac.job_output(job)["running"]:
                ac.forget_job(job)

if __name__ == "__main__":
    unittest.main()
