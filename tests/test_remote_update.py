import http.server
import json
import subprocess
import sys
import threading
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


class FakeUpdateApi(http.server.BaseHTTPRequestHandler):
    responses = {}

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        data = json.dumps(
            self.responses.get(self.path, {"ok": True}), ensure_ascii=False
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class RemoteUpdateScriptTests(unittest.TestCase):
    """直接执行下发到目标机的更新脚本，验证它如何回传结果。"""

    def run_script(self, responses):
        handler = type("Handler", (FakeUpdateApi,), {"responses": responses})
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            body = remote.REMOTE_UPDATE.split("<<'PY'\n", 1)[1].rsplit("\nPY\n", 1)[0]
            completed = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    body,
                    "http://192.0.2.10:8737",
                    str(server.server_address[1]),
                ],
                capture_output=True,
                timeout=60,
            )
        finally:
            server.shutdown()
            server.server_close()
        output = completed.stdout.decode("utf-8", errors="replace")
        return completed.returncode, remote.parse_report(output)

    def test_unreachable_sources_make_the_batch_task_fail(self):
        code, report = self.run_script(
            {
                "/api/update/check": {
                    "ok": False,
                    "available": False,
                    "version": "0.1.1",
                    "checked": 0,
                    "failed": 1,
                    "message": "无法访问任何更新源（已尝试 1 个）",
                    "errors": ["http://192.0.2.10:8737: timed out"],
                }
            }
        )

        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        self.assertIn("无法访问任何更新源", report["reason"])
        self.assertNotIn("已是最新", report["reason"])

    def test_up_to_date_target_still_succeeds(self):
        code, report = self.run_script(
            {
                "/api/update/check": {
                    "ok": True,
                    "available": False,
                    "version": "0.1.1",
                    "checked": 1,
                    "failed": 0,
                    "message": "已检查 1 个更新源，当前已是最新版本",
                }
            }
        )

        self.assertEqual(code, 0)
        self.assertTrue(report["ok"])
        self.assertIn("已是最新版本", report["reason"])

    def test_available_update_is_applied_and_reported(self):
        code, report = self.run_script(
            {
                "/api/update/check": {
                    "ok": True,
                    "available": True,
                    "version": "0.2.0",
                    "seed": "http://192.0.2.10:8737",
                    "sha256": "",
                },
                "/api/update/apply": {"ok": True, "version": "0.2.0"},
            }
        )

        self.assertEqual(code, 0)
        self.assertTrue(report["ok"])
        self.assertEqual(report["reason"], "更新完成")
        self.assertEqual(report["version"], "0.2.0")


if __name__ == "__main__":
    unittest.main()
