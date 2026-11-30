import unittest
from unittest import mock

from core import capabilities


class PlatformCapabilityTests(unittest.TestCase):
    def test_only_linux_is_a_full_capability_host(self):
        with mock.patch.object(capabilities.os, "name", "posix"):
            with mock.patch.object(
                capabilities.os, "uname", return_value=mock.Mock(sysname="Linux"), create=True
            ):
                self.assertTrue(capabilities.is_linux())
            with mock.patch.object(
                capabilities.os, "uname", return_value=mock.Mock(sysname="Darwin"), create=True
            ):
                self.assertFalse(capabilities.is_linux())

    def test_windows_is_a_control_host(self):
        with mock.patch.object(capabilities.os, "name", "nt"):
            self.assertFalse(capabilities.is_linux())


if __name__ == "__main__":
    unittest.main()
