import unittest
from unittest import mock

from core import remote, ros
from core.apt import Apt
from core.runner import Result


class SshOutputTests(unittest.TestCase):
    def test_first_connection_warning_does_not_shift_system_fields(self):
        client = remote.SshClient(
            {"ip": "192.0.2.10", "username": "robot", "password": "secret"}
        )
        output = (
            "Warning: Permanently added '192.0.2.10' (ED25519) to the list of known hosts.\r\n"
            "Linux|x86_64|amd64|/home/robot\n"
        )

        with mock.patch.object(client, "run", return_value=(True, output)):
            result = client.install_software(b"archive", port=8737)

        self.assertTrue(result["ok"])
        self.assertEqual(result["arch"], "amd64 (x86-64)")

    def test_private_upload_uses_restrictive_umask(self):
        client = remote.SshClient({"ip": "192.0.2.10"})
        with mock.patch.object(client, "run", return_value=(True, "")) as run:
            self.assertTrue(client.upload(b"secret", "/tmp/felisros/sudo.txt", private=True))

        command = run.call_args.args[0]
        self.assertIn("umask 077", command)
        self.assertIn("cat >", command)


class AptAvailabilityTests(unittest.TestCase):
    def test_custom_base_package_requires_a_candidate(self):
        runner = mock.Mock()
        runner.run.return_value = Result(0, "custom:\n  Installed: (none)\n  Candidate: (none)\n")
        apt = Apt(runner)

        with mock.patch.object(ros, "custom_base_packages", return_value=["ros-lab-ros-base"]):
            with mock.patch.object(ros, "version_for_package", return_value="lab"):
                found = apt.search_base()

        self.assertNotIn("lab", found)

    def test_search_accepts_digits_and_hyphens_in_version_names(self):
        runner = mock.Mock()
        runner.run.return_value = Result(0, "ros-demo-2-ros-base - ROS base\n")
        found = Apt(runner).search_base()

        self.assertEqual(found.get("demo-2"), "ros-demo-2-ros-base")


if __name__ == "__main__":
    unittest.main()
