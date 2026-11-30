import os
import tempfile
import unittest
from unittest import mock

from core import shellenv


class LoginShellTests(unittest.TestCase):
    def test_explicit_user_reads_passwd(self):
        entry = mock.Mock(pw_shell="/usr/bin/zsh")
        fake_pwd = mock.Mock()
        fake_pwd.getpwnam.return_value = entry
        with mock.patch.object(shellenv, "pwd", fake_pwd):
            self.assertEqual(shellenv.login_shell("alice"), "/usr/bin/zsh")
        fake_pwd.getpwnam.assert_called_once_with("alice")

    def test_current_user_reads_passwd_by_uid(self):
        entry = mock.Mock(pw_shell="/bin/bash")
        fake_pwd = mock.Mock()
        fake_pwd.getpwuid.return_value = entry
        with mock.patch.object(shellenv, "pwd", fake_pwd):
            with mock.patch.object(shellenv.os, "getuid", create=True, return_value=1000):
                self.assertEqual(shellenv.login_shell(), "/bin/bash")
        fake_pwd.getpwuid.assert_called_once_with(1000)

    def test_unknown_user_or_missing_pwd_module_returns_empty(self):
        fake_pwd = mock.Mock()
        fake_pwd.getpwnam.side_effect = KeyError("ghost")
        with mock.patch.object(shellenv, "pwd", fake_pwd):
            self.assertEqual(shellenv.login_shell("ghost"), "")
        with mock.patch.object(shellenv, "pwd", None):
            self.assertEqual(shellenv.login_shell("alice"), "")


class RcPathTests(unittest.TestCase):
    def test_zsh_login_shell_selects_zshrc(self):
        with mock.patch.object(shellenv, "login_shell", return_value="/bin/zsh"):
            path = shellenv.rc_path("/home/alice", "alice")
        self.assertEqual(path, os.path.join("/home/alice", ".zshrc"))

    def test_bash_login_shell_selects_bashrc(self):
        with mock.patch.object(shellenv, "login_shell", return_value="/bin/bash"):
            path = shellenv.rc_path("/home/alice", "alice")
        self.assertEqual(path, os.path.join("/home/alice", ".bashrc"))

    def test_unknown_target_user_does_not_trust_process_shell(self):
        # sudo 下 $SHELL 是 root 的 shell，查不到目标用户时不能据此写 .zshrc
        with mock.patch.object(shellenv, "login_shell", return_value=""):
            with mock.patch.dict(os.environ, {"SHELL": "/bin/zsh"}):
                path = shellenv.rc_path("/home/alice", "alice")
        self.assertEqual(path, os.path.join("/home/alice", ".bashrc"))

    def test_current_user_falls_back_to_shell_env(self):
        with mock.patch.object(shellenv, "login_shell", return_value=""):
            with mock.patch.dict(os.environ, {"SHELL": "/usr/local/bin/zsh"}):
                path = shellenv.rc_path("/home/alice")
        self.assertEqual(path, os.path.join("/home/alice", ".zshrc"))

    def test_no_shell_information_defaults_to_bash(self):
        with mock.patch.object(shellenv, "login_shell", return_value=""):
            with mock.patch.dict(os.environ, {"SHELL": ""}):
                path = shellenv.rc_path("/home/alice")
        self.assertEqual(path, os.path.join("/home/alice", ".bashrc"))


class SetupScriptTests(unittest.TestCase):
    def test_zsh_rc_prefers_existing_setup_zsh(self):
        with mock.patch.object(shellenv.os.path, "exists", return_value=True):
            self.assertEqual(
                shellenv.setup_script("jazzy", "/home/alice/.zshrc"),
                "/opt/ros/jazzy/setup.zsh",
            )

    def test_zsh_rc_falls_back_when_setup_zsh_missing(self):
        # ROS 1 不提供 setup.zsh，zsh 也只能 source setup.bash
        with mock.patch.object(shellenv.os.path, "exists", return_value=False):
            self.assertEqual(
                shellenv.setup_script("noetic", "/home/alice/.zshrc"),
                "/opt/ros/noetic/setup.bash",
            )

    def test_bash_rc_always_uses_setup_bash(self):
        with mock.patch.object(shellenv.os.path, "exists", return_value=True):
            self.assertEqual(
                shellenv.setup_script("jazzy", "/home/alice/.bashrc"),
                "/opt/ros/jazzy/setup.bash",
            )


class WriteBlockTests(unittest.TestCase):
    def test_replaces_stale_block_and_keeps_user_content(self):
        with tempfile.TemporaryDirectory() as home:
            path = os.path.join(home, ".zshrc")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(
                    "alias ll='ls -l'\n\n"
                    + shellenv.BLOCK_START
                    + "\nsource /opt/ros/foxy/setup.bash\n"
                    + shellenv.BLOCK_END
                    + "\n"
                )
            with mock.patch.object(shellenv, "setup_script", return_value="/opt/ros/jazzy/setup.zsh"):
                shellenv.write_block(path, "jazzy")
            with open(path, encoding="utf-8") as handle:
                body = handle.read()

        self.assertIn("alias ll='ls -l'", body)
        self.assertIn("source /opt/ros/jazzy/setup.zsh", body)
        self.assertNotIn("foxy", body)
        self.assertEqual(body.count(shellenv.BLOCK_START), 1)


class ConfigureTests(unittest.TestCase):
    def test_sudo_user_with_zsh_gets_zshrc(self):
        runner = mock.Mock()
        report = mock.Mock()
        with tempfile.TemporaryDirectory() as home:
            with mock.patch.object(shellenv, "home_dir", return_value=(home, "alice")):
                with mock.patch.object(shellenv, "login_shell", return_value="/usr/bin/zsh"):
                    with mock.patch.object(
                        shellenv, "setup_script", return_value="/opt/ros/jazzy/setup.zsh"
                    ):
                        with mock.patch.object(shellenv, "fix_rosidl"):
                            shellenv.configure(runner, "jazzy", report)

            self.assertTrue(os.path.exists(os.path.join(home, ".zshrc")))
            self.assertFalse(os.path.exists(os.path.join(home, ".bashrc")))
            with open(os.path.join(home, ".zshrc"), encoding="utf-8") as handle:
                self.assertIn("source /opt/ros/jazzy/setup.zsh", handle.read())

        runner.run.assert_called_once()
        self.assertIn("chown alice", runner.run.call_args[0][0])
        report.assert_called()


if __name__ == "__main__":
    unittest.main()
