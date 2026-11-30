import json
import os
import tempfile
import unittest
from unittest import mock

from core import config
from core.fleet import Fleet


class FleetSnapshotTests(unittest.TestCase):
    def test_snapshot_never_exposes_credentials(self):
        fleet = Fleet()
        fleet.devices = [
            {
                "ip": "192.0.2.10",
                "alias": "robot",
                "status": "pending",
                "password": "ssh-secret",
                "sudo_password": "sudo-secret",
                "password_ref": "",
                "sudo_password_ref": "${ROBOT_PASSWORD}",
            }
        ]

        state = fleet.snapshot()
        device = state["devices"][0]

        self.assertNotIn("password", device)
        self.assertNotIn("sudo_password", device)
        self.assertTrue(device["has_password"])
        self.assertTrue(device["has_sudo_password"])
        self.assertEqual(device["ip"], "192.0.2.10")
        self.assertEqual(fleet.devices[0]["password"], "ssh-secret")

    def test_cancelled_task_marks_pending_devices_and_is_not_successful(self):
        fleet = Fleet()
        fleet.devices = [
            {"ip": "192.0.2.10", "status": "pending", "password": "secret"},
            {"ip": "192.0.2.11", "status": "ok", "reason": "done"},
        ]
        fleet.ok_count = 1
        fleet.cancel_flag.set()

        fleet._finish()
        state = fleet.snapshot()
        done = fleet.bus.events[-1]

        self.assertTrue(state["finished"])
        self.assertTrue(state["cancelled"])
        self.assertEqual(state["devices"][0]["status"], "cancelled")
        self.assertFalse(done["ok"])
        self.assertNotIn("password", state["devices"][0])


class FleetConfigTests(unittest.TestCase):
    def test_duplicate_device_addresses_are_rejected(self):
        payload = {
            "schema": config.FLEET_SCHEMA,
            "devices": [{"ip": "192.0.2.10"}, {"ip": "192.0.2.10"}],
        }

        with self.assertRaises(config.ConfigError):
            config.parse_fleet(payload)

    def test_support_must_be_an_object(self):
        payload = {"schema": config.VERSION_SCHEMA, "support": ["ustc"]}

        with self.assertRaises(config.ConfigError):
            config.parse_versions(payload)

    @unittest.skipIf(os.name == "nt", "POSIX file modes are not available on Windows")
    def test_private_json_is_created_with_0600(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(config, "config_dir", return_value=directory):
                path = config.save_presets(
                    {"default": "lab", "profiles": [{"name": "lab", "password": "secret"}]}
                )
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_failed_private_write_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(config, "config_dir", return_value=directory):
                path = config.save_presets(
                    {"default": "old", "profiles": [{"name": "old", "password": "old-secret"}]}
                )
                with mock.patch.object(config.json, "dump", side_effect=OSError("disk full")):
                    with self.assertRaises(OSError):
                        config.save_presets(
                            {
                                "default": "new",
                                "profiles": [{"name": "new", "password": "new-secret"}],
                            }
                        )
                with open(path, encoding="utf-8") as handle:
                    saved = json.load(handle)

        self.assertEqual(saved["default"], "old")
        self.assertEqual(saved["profiles"][0]["password"], "old-secret")


if __name__ == "__main__":
    unittest.main()
