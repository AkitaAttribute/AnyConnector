import unittest
from unittest.mock import Mock, patch
import anyconnector as ac

class IdleUpdateTests(unittest.TestCase):
    def setUp(self):
        self.info = {"scope":"user", "process_elevated":False, "path":"/home/user/.local/bin/AnyConnector"}
        self.saved = (ac.active_calls, ac.last_activity, ac.applying_update, ac.jobs, ac.update_requests)
        ac.active_calls = 0
        ac.last_activity = 100
        ac.applying_update = False
        ac.jobs = {}
        ac.update_requests = {"update": {"status":"waiting_for_idle","installation":self.info}}

    def tearDown(self):
        ac.active_calls, ac.last_activity, ac.applying_update, ac.jobs, ac.update_requests = self.saved

    def test_waits_for_quiet_window(self):
        self.assertFalse(ac.idle_state(159)["idle"])
        self.assertTrue(ac.idle_state(160)["idle"])

    def test_busy_call_and_job_block(self):
        ac.active_calls = 1
        self.assertFalse(ac.idle_state(200)["idle"])
        ac.active_calls = 0
        proc = Mock()
        proc.poll.return_value = None
        ac.jobs["job"] = (proc, "log")
        self.assertFalse(ac.idle_state(200)["idle"])
        proc.poll.return_value = 0
        self.assertTrue(ac.idle_state(200)["idle"])

    def test_claim_is_exclusive(self):
        with patch.object(ac, "installation_info", return_value=self.info), patch.object(ac, "load_settings", return_value={"auto_update":True}), patch.object(ac, "automatic_application_supported", return_value=True):
            self.assertIsNone(ac.claim_idle_update(159))
            request, result = ac.claim_idle_update(160)
            self.assertEqual(request, "update")
            self.assertEqual(result["status"], "applying")
            self.assertIsNone(ac.claim_idle_update(200))

    def test_disable_before_idle(self):
        with patch.object(ac, "installation_info", return_value=self.info), patch.object(ac, "load_settings", return_value={"auto_update":False}):
            self.assertIsNone(ac.claim_idle_update(200))
            self.assertEqual(ac.update_requests["update"]["status"], "staged")

    def test_status_poll_does_not_reset_idle(self):
        def update_status():
            return ac.active_calls
        with patch.object(ac.mcp, "tool") as tool:
            ac.tracked_tool(update_status)
            wrapped = tool.return_value.call_args.args[0]
            self.assertEqual(wrapped(), 1)
            self.assertEqual(ac.last_activity, 100)
            self.assertEqual(ac.active_calls, 0)

    def test_call_releases_activity_on_failure(self):
        def failing_tool():
            raise RuntimeError("test")
        with patch.object(ac.mcp, "tool") as tool:
            ac.tracked_tool(failing_tool)
            wrapped = tool.return_value.call_args.args[0]
            with self.assertRaises(RuntimeError):
                wrapped()
            self.assertEqual(ac.active_calls, 0)

    def test_failure_unblocks_tools(self):
        ac.applying_update = True
        ac.finish_idle_update("update", None, ValueError("checksum"))
        self.assertFalse(ac.applying_update)
        self.assertEqual(ac.update_requests["update"]["status"], "failed")

if __name__ == "__main__":
    unittest.main()
