import unittest
from unittest import mock

from core import remote

REPORT = 'FELISROS_REPORT {"ok": true, "version": "0.1.2", "reason": "更新完成"}'


class UpdateRestartTests(unittest.TestCase):
    def run_update(self, restart_ok=True, probe_ok=True, port=8737):
        client = remote.SshClient({"ip": "192.0.2.10", "username": "robot"})
        commands = []

        def fake_run(command, stdin=None, timeout=900):
            commands.append(command)
            if "uname -s" in command:
                return True, "Linux|x86_64|/home/robot\n"
            if "test -f" in command:
                return True, "INSTALLED\n"
            if "FELISROS_REPORT" in command:
                return True, REPORT + "\n"
            if "pkill -f" in command:
                return restart_ok, "restart failed"
            if command.startswith('python3 -c "import time,urllib.request,sys'):
                return probe_ok, ""
            if "ps -ef" in command:
                return True, "diagnostic text"
            return True, ""

        reports = []
        with mock.patch.object(client, "run", side_effect=fake_run):
            result = client.update_software(
                "http://seed", port=port, report=lambda *args: reports.append(args)
            )
        return result, commands, reports

    def test_restart_failure_marks_update_failed(self):
        result, commands, reports = self.run_update(restart_ok=False)

        self.assertFalse(result["ok"])
        self.assertIn("重启服务失败", result["reason"])
        self.assertEqual(reports[-1][1], "err")
        self.assertFalse(
            any(
                cmd.startswith('python3 -c "import time,urllib.request,sys')
                for cmd in commands
            )
        )

    def test_restart_ok_but_service_unresponsive_marks_failed(self):
        result, commands, reports = self.run_update(probe_ok=False)

        self.assertFalse(result["ok"])
        self.assertIn("服务未响应", result["reason"])
        self.assertIn("diagnostic text", result["reason"])
        self.assertEqual(reports[-1][1], "err")
        self.assertTrue(any("ps -ef" in cmd for cmd in commands))

    def test_probe_uses_configured_port_and_reports_success(self):
        result, commands, reports = self.run_update(port=9000)

        self.assertTrue(result["ok"])
        self.assertEqual(result["reason"], "更新完成")
        self.assertEqual(reports[-1][1], "ok")
        probe = [
            cmd
            for cmd in commands
            if cmd.startswith('python3 -c "import time,urllib.request,sys')
        ]
        self.assertEqual(len(probe), 1)
        self.assertIn("127.0.0.1:9000/api/env", probe[0])


if __name__ == "__main__":
    unittest.main()
