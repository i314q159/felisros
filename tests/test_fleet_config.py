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


class FleetStartWorkerTests(unittest.TestCase):
    def _config(self):
        return {"devices": [{"ip": "192.0.2.10", "selected": True}]}

    def test_non_numeric_workers_is_rejected_before_task_starts(self):
        fleet = Fleet()

        ok, message = fleet.start(
            self._config(), deploy={"name": "demo"}, task="ros", workers="many"
        )

        self.assertFalse(ok)
        self.assertIn("并发数量", message)
        self.assertFalse(fleet.running)
        self.assertIsNone(fleet.thread)

    def test_out_of_range_workers_is_rejected(self):
        fleet = Fleet()

        for workers in (-1, 100):
            ok, message = fleet.start(
                self._config(), deploy={"name": "demo"}, task="ros", workers=workers
            )
            self.assertFalse(ok, workers)
            self.assertIn("并发数量", message)
        self.assertFalse(fleet.running)

    def test_workers_are_normalized_at_entry(self):
        fleet = Fleet()

        with mock.patch("core.fleet.threading.Thread") as thread_cls:
            ok, message = fleet.start(
                self._config(), deploy={"name": "demo"}, task="ros", workers="8"
            )

        self.assertTrue(ok, message)
        thread_cls.assert_called_once()
        self.assertEqual(thread_cls.call_args.kwargs["args"][3], 8)

    def test_start_reads_port_and_workers_from_manifest(self):
        fleet = Fleet()
        fleet_config = dict(self._config(), port=9000, workers=10)

        with mock.patch("core.fleet.threading.Thread") as thread_cls:
            ok, message = fleet.start(fleet_config, deploy={"name": "demo"}, task="ros")

        self.assertTrue(ok, message)
        args = thread_cls.call_args.kwargs["args"]
        self.assertEqual(args[3], 10)
        self.assertEqual(args[6], 9000)

    def test_explicit_port_and_workers_override_manifest(self):
        fleet = Fleet()
        fleet_config = dict(self._config(), port=9000, workers=10)

        with mock.patch("core.fleet.threading.Thread") as thread_cls:
            ok, message = fleet.start(
                fleet_config,
                deploy={"name": "demo"},
                task="ros",
                port=8080,
                workers=4,
            )

        self.assertTrue(ok, message)
        args = thread_cls.call_args.kwargs["args"]
        self.assertEqual(args[3], 4)
        self.assertEqual(args[6], 8080)


class FleetCliTests(unittest.TestCase):
    def test_run_fleet_uses_manifest_port_and_workers(self):
        import io
        from contextlib import redirect_stdout

        import app

        payload = {
            "schema": config.FLEET_SCHEMA,
            "port": 9000,
            "workers": 10,
            "task": "software",
            "devices": [{"ip": "192.0.2.10", "selected": True}],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "fleet.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
            with mock.patch("app.Fleet") as fleet_cls, mock.patch(
                "app.lan_addresses", return_value=["192.0.2.1"]
            ):
                fleet_cls.return_value.start.return_value = (False, "stop")
                with redirect_stdout(io.StringIO()):
                    code = app.run_fleet(path, None)

        self.assertEqual(code, 1)
        start = fleet_cls.return_value.start.call_args
        self.assertEqual(start.args[0]["workers"], 10)
        self.assertEqual(start.kwargs["port"], 9000)


class FleetConfigTests(unittest.TestCase):
    def test_duplicate_device_addresses_are_rejected(self):
        payload = {
            "schema": config.FLEET_SCHEMA,
            "devices": [{"ip": "192.0.2.10"}, {"ip": "192.0.2.10"}],
        }

        with self.assertRaises(config.ConfigError):
            config.parse_fleet(payload)

    def test_non_boolean_selected_is_rejected(self):
        for value in ("false", "true", 0, 1, None):
            with self.subTest(selected=value):
                payload = {
                    "schema": config.FLEET_SCHEMA,
                    "devices": [{"ip": "192.0.2.10", "selected": value}],
                }
                with self.assertRaises(config.ConfigError) as caught:
                    config.parse_fleet(payload)
                self.assertIn("selected", str(caught.exception))

    def test_clearing_versions_keeps_current_fleet(self):
        self.addCleanup(config.MEMORY.__setitem__, "fleet", config.MEMORY["fleet"])
        with tempfile.TemporaryDirectory() as directory:
            versions = os.path.join(directory, "versions.json")
            with open(versions, "w", encoding="utf-8") as handle:
                handle.write("{}")
            with mock.patch.object(config, "config_dir", return_value=directory):
                config.MEMORY["fleet"] = {"name": "kept"}
                config.clear()

                self.assertEqual(config.current_fleet(), {"name": "kept"})
                self.assertFalse(os.path.exists(versions))

    def test_workers_are_preserved_with_a_safe_default(self):
        fleet = config.parse_fleet(
            {
                "schema": config.FLEET_SCHEMA,
                "workers": 10,
                "devices": [{"ip": "192.0.2.10"}],
            }
        )

        self.assertEqual(fleet["workers"], 10)
        self.assertEqual(config.parse_fleet({"schema": config.FLEET_SCHEMA})["workers"], 3)
        self.assertEqual(
            config.parse_fleet({"schema": config.FLEET_SCHEMA, "workers": "many"})["workers"],
            3,
        )

    def test_boolean_selected_is_preserved(self):
        fleet = config.parse_fleet(
            {
                "schema": config.FLEET_SCHEMA,
                "devices": [
                    {"ip": "192.0.2.10", "selected": False},
                    {"ip": "192.0.2.11"},
                ],
            }
        )

        self.assertFalse(fleet["devices"][0]["selected"])
        self.assertTrue(fleet["devices"][1]["selected"])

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
