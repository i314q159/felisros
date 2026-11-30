import io
import os
import threading
import unittest
from unittest import mock

from core import installer, ros, rosrepo, shellenv, sysrepo
from core.runner import Result, Runner


class FakeSystem:
    pretty = "Ubuntu"
    version = "24.04"
    codename = "noble"
    arch = "amd64"
    free_gb = 20


class FakeRunner:
    def __init__(self):
        self.cancelled = threading.Event()

    def emit(self, text, level="out"):
        pass


class FakeApt:
    def __init__(self, install_result):
        self.install_result = install_result

    def repair(self):
        return True

    def install_with_repair(self, packages, report=None):
        return self.install_result

    def install(self, packages, timeout=3600):
        return Result(0)


class InstallerRegressionTests(unittest.TestCase):
    def _installer(self, install_result):
        value = installer.Installer(FakeSystem())
        value.runner = FakeRunner()
        value.apt = FakeApt(install_result)
        return value

    def _flow_config(self):
        return {
            "mode": "deploy",
            "version": "jazzy",
            "kind": "base",
            "mirror": "auto",
            "change_system_source": False,
            "extra_packages": [],
        }

    def test_primary_package_failure_stops_before_environment_and_verification(self):
        value = self._installer(Result(100, "E: package download failed"))
        with mock.patch.object(value, "_ensure_sudo", return_value=(True, "")):
            with mock.patch.object(
                rosrepo, "ensure", return_value=([{"mirror": "ustc"}], {"jazzy": "ros-jazzy-ros-base"})
            ):
                with mock.patch.object(shellenv, "configure") as configure:
                    with mock.patch.object(ros, "verify", return_value=True) as verify:
                        result = value._flow(self._flow_config())

        self.assertFalse(result["ok"])
        self.assertIn("package download failed", result["reason"])
        configure.assert_not_called()
        verify.assert_not_called()

    def test_root_is_rejected_before_the_sudo_probe(self):
        value = self._installer(Result(0))
        with mock.patch("core.installer.is_root", return_value=True):
            with mock.patch.object(value.runner, "run", create=True) as run:
                ok, reason = value._ensure_sudo()

        self.assertFalse(ok)
        self.assertEqual(reason, installer.ROOT_INSTALL_DENIED)
        run.assert_not_called()

    def test_root_stops_flow_before_touching_apt(self):
        value = self._installer(Result(0))
        with mock.patch.object(
            value, "_ensure_sudo", return_value=(False, installer.ROOT_INSTALL_DENIED)
        ):
            with mock.patch.object(value.apt, "repair") as repair:
                result = value._flow(self._flow_config())

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], installer.ROOT_INSTALL_DENIED)
        repair.assert_not_called()

    def test_cancel_immediately_after_start_is_not_lost(self):
        value = installer.Installer(FakeSystem())

        with mock.patch("core.installer.threading.Thread.start"):
            self.assertTrue(value.start(self._flow_config())[0])
            self.assertIsNotNone(value.runner)
            value.cancel()

        self.assertTrue(value.runner.cancelled.is_set())

    def test_cancel_during_environment_configuration_cannot_report_success(self):
        value = self._installer(Result(0))
        with mock.patch.object(value, "_ensure_sudo", return_value=(True, "")):
            with mock.patch.object(
                rosrepo, "ensure", return_value=([{"mirror": "ustc"}], {"jazzy": "ros-jazzy-ros-base"})
            ):
                with mock.patch.object(
                    shellenv, "configure", side_effect=lambda *args: value.runner.cancelled.set()
                ):
                    with mock.patch.object(ros, "verify", return_value=True):
                        result = value._flow(self._flow_config())

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "已取消")

    def test_flow_exception_is_reported_in_reason(self):
        value = self._installer(Result(0))
        with mock.patch.object(value, "_flow", side_effect=RuntimeError("apt lock busy")):
            value._run(self._flow_config())

        result = value.state["result"]
        self.assertFalse(result["ok"])
        self.assertIn("apt lock busy", result["reason"])
        self.assertNotIn("unknown", result["reason"])
        self.assertEqual(value.state["message"], result["reason"])

    def test_cancel_is_logged_only_once(self):
        value = self._installer(Result(0))
        value.runner.cancelled.set()
        with mock.patch.object(
            value, "_flow", side_effect=lambda config: value._cancelled({"ok": False})
        ):
            value._run(self._flow_config())

        messages = [
            event["text"]
            for event in value.bus.events
            if event.get("type") == "log" and "已取消本次安装" in event.get("text", "")
        ]
        self.assertEqual(messages, ["已取消本次安装"])
        self.assertEqual(value.state["result"]["reason"], "已取消")
        self.assertFalse(value.state["ok"])

    def test_unrecoverable_system_source_failure_stops_before_ros_source(self):
        value = self._installer(Result(0))
        config = dict(self._flow_config(), change_system_source=True)
        with mock.patch.object(value, "_ensure_sudo", return_value=(True, "")):
            with mock.patch.object(
                sysrepo,
                "switch",
                return_value={
                    "source": None,
                    "preserved": False,
                    "reason": "系统源切换失败且无法恢复原配置",
                },
            ):
                with mock.patch.object(rosrepo, "ensure") as ensure:
                    result = value._flow(config)

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "系统源切换失败且无法恢复原配置")
        ensure.assert_not_called()

    def test_restored_system_source_continues_with_ros_source(self):
        value = self._installer(Result(0))
        config = dict(self._flow_config(), change_system_source=True)
        with mock.patch.object(value, "_ensure_sudo", return_value=(True, "")):
            with mock.patch.object(
                sysrepo, "switch", return_value={"source": None, "preserved": True, "reason": ""}
            ):
                with mock.patch.object(
                    rosrepo,
                    "ensure",
                    return_value=([{"mirror": "ustc"}], {"jazzy": "ros-jazzy-ros-base"}),
                ):
                    with mock.patch.object(shellenv, "configure"):
                        with mock.patch.object(ros, "verify", return_value=True):
                            result = value._flow(config)

        self.assertTrue(result["ok"])

    @unittest.skipIf(os.name == "nt", "POSIX process groups are not available on Windows")
    def test_cancel_terminates_the_whole_process_group(self):
        process = mock.Mock(pid=4321, returncode=None)
        process.poll.return_value = None
        process.stdout = io.StringIO("")
        process.wait.return_value = 0
        runner = Runner()

        with mock.patch("core.runner.subprocess.Popen", return_value=process) as popen:
            runner.run("sleep 10")
            self.assertTrue(popen.call_args.kwargs["start_new_session"])

            runner.process = process
            with mock.patch("core.runner.os.getpgid", return_value=4321):
                with mock.patch("core.runner.os.killpg") as killpg:
                    runner.cancel()

        killpg.assert_called_once()


if __name__ == "__main__":
    unittest.main()
