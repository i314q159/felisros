import unittest
from unittest import mock

from core import mirrors, sysrepo


class FakeSystem:
    def __init__(self, distro="ubuntu", codename="noble", arch="amd64"):
        self.distro = distro
        self.codename = codename
        self.arch = arch


class MirrorTemplateTests(unittest.TestCase):
    def test_i386_uses_archive_mirror_not_ports(self):
        system = FakeSystem(arch="i386")

        self.assertEqual(mirrors.candidates(system), mirrors.UBUNTU_MIRRORS)

    def test_arm64_uses_ports_mirror(self):
        system = FakeSystem(arch="arm64")

        self.assertEqual(mirrors.candidates(system), mirrors.UBUNTU_PORTS_MIRRORS)

    def test_debian_before_bookworm_has_no_non_free_firmware(self):
        for codename in ("buster", "bullseye"):
            with self.subTest(codename=codename):
                text = mirrors.render(
                    FakeSystem(distro="debian", codename=codename),
                    "https://mirrors.ustc.edu.cn/debian",
                )
                self.assertNotIn("non-free-firmware", text)
                self.assertIn("main contrib non-free", text)

    def test_debian_bookworm_has_non_free_firmware(self):
        text = mirrors.render(
            FakeSystem(distro="debian", codename="bookworm"),
            "https://mirrors.ustc.edu.cn/debian",
        )

        self.assertIn("non-free-firmware", text)


def _result(ok):
    return mock.Mock(ok=ok)


class SwitchRollbackTests(unittest.TestCase):
    def setUp(self):
        self.runner = mock.Mock()
        self.apt = mock.Mock()
        self.system = FakeSystem()
        self.state = {
            "target": "/etc/apt/sources.list",
            "existed": True,
            "path": "/tmp/felisros-sources-test.bak",
        }
        self.ranked = [
            {"name": "ustc", "label": "中科大", "url": "https://a", "speed": 10, "status": "ok"},
            {"name": "tsinghua", "label": "清华", "url": "https://b", "speed": 5, "status": "ok"},
        ]

    def test_all_candidates_failing_restores_original_sources(self):
        self.apt.update.return_value = _result(False)
        with mock.patch.object(mirrors, "rank", return_value=self.ranked):
            with mock.patch.object(mirrors, "snapshot", return_value=self.state):
                with mock.patch.object(mirrors, "write", return_value=True):
                    with mock.patch.object(mirrors, "restore", return_value=True) as restore:
                        result = sysrepo.switch(self.runner, self.apt, self.system)

        self.assertIsNone(result["source"])
        self.assertTrue(result["preserved"])
        restore.assert_called_once_with(self.runner, self.state)

    def test_rollback_failure_is_surfaced(self):
        self.apt.update.return_value = _result(False)
        with mock.patch.object(mirrors, "rank", return_value=self.ranked):
            with mock.patch.object(mirrors, "snapshot", return_value=self.state):
                with mock.patch.object(mirrors, "write", return_value=True):
                    with mock.patch.object(mirrors, "restore", return_value=False):
                        result = sysrepo.switch(self.runner, self.apt, self.system)

        self.assertIsNone(result["source"])
        self.assertFalse(result["preserved"])
        self.assertIn("无法恢复", result["reason"])

    def test_successful_source_is_kept_without_rollback(self):
        self.apt.update.side_effect = [_result(False), _result(True)]
        with mock.patch.object(mirrors, "rank", return_value=self.ranked):
            with mock.patch.object(mirrors, "snapshot", return_value=self.state):
                with mock.patch.object(mirrors, "write", return_value=True):
                    with mock.patch.object(mirrors, "restore") as restore:
                        result = sysrepo.switch(self.runner, self.apt, self.system)

        self.assertEqual(result["source"]["name"], "tsinghua")
        self.assertTrue(result["preserved"])
        restore.assert_not_called()

    def test_no_usable_mirror_keeps_original_without_writing(self):
        failed = [
            {"name": "ustc", "label": "中科大", "url": "https://a", "speed": 0, "status": "fail"}
        ]
        with mock.patch.object(mirrors, "rank", return_value=failed):
            with mock.patch.object(mirrors, "snapshot") as snapshot:
                with mock.patch.object(mirrors, "write") as write:
                    result = sysrepo.switch(self.runner, self.apt, self.system)

        self.assertIsNone(result["source"])
        self.assertTrue(result["preserved"])
        snapshot.assert_not_called()
        write.assert_not_called()

    def test_unavailable_snapshot_skips_writing(self):
        with mock.patch.object(mirrors, "rank", return_value=self.ranked):
            with mock.patch.object(mirrors, "snapshot", return_value=None):
                with mock.patch.object(mirrors, "write") as write:
                    result = sysrepo.switch(self.runner, self.apt, self.system)

        self.assertIsNone(result["source"])
        self.assertTrue(result["preserved"])
        write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
