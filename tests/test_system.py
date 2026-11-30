import unittest
from unittest import mock

from core import system


class SudoStateTests(unittest.TestCase):
    def test_root_is_reported_as_blocked_from_installing(self):
        with mock.patch.object(system, "is_root", return_value=True):
            state = system.sudo_state()

        self.assertTrue(state["root"])
        self.assertFalse(state["install_allowed"])
        self.assertEqual(state["reason"], system.ROOT_INSTALL_DENIED)

    def test_normal_user_with_passwordless_sudo_may_install(self):
        probe = mock.Mock(returncode=0)
        with mock.patch.object(system, "is_root", return_value=False):
            with mock.patch.object(system.shutil, "which", return_value="/usr/bin/sudo"):
                with mock.patch.object(system.subprocess, "run", return_value=probe):
                    state = system.sudo_state()

        self.assertTrue(state["available"])
        self.assertTrue(state["passwordless"])
        self.assertTrue(state["install_allowed"])

    def test_missing_sudo_also_blocks_installing(self):
        with mock.patch.object(system, "is_root", return_value=False):
            with mock.patch.object(system.shutil, "which", return_value=None):
                state = system.sudo_state()

        self.assertFalse(state["available"])
        self.assertFalse(state["install_allowed"])
        self.assertIn("sudo", state["reason"])


if __name__ == "__main__":
    unittest.main()
