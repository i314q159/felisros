import io
import json
import os
import tarfile
import tempfile
import threading
import time
import unittest
from unittest import mock

from core import peers, release


class LegacyArchive:
    """Simulate Python versions without tarfile's extraction filter."""

    def __init__(self, members):
        self.members = members
        self.called = False

    def getmembers(self):
        return self.members

    def extractall(self, target, filter=None):
        if filter is not None:
            raise TypeError("filter is not supported")
        self.called = True


class ReleaseSecurityTests(unittest.TestCase):
    def test_missing_or_malformed_digest_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "package.tar.gz")
            with open(path, "wb") as handle:
                handle.write(b"package")
            for digest in ("", "not-a-digest", "a" * 63, "g" * 64):
                with self.subTest(digest=digest):
                    with self.assertRaises(ValueError):
                        release.verify(path, digest)

    def test_valid_digest_is_compared_case_insensitively(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "package.tar.gz")
            with open(path, "wb") as handle:
                handle.write(b"package")
            digest = release.sha256(path).upper()
            self.assertTrue(release.verify(path, digest))

    def test_legacy_extraction_rejects_links_and_traversal(self):
        cases = []

        traversal = tarfile.TarInfo("safe/../../escape")
        traversal.size = 0
        cases.append(traversal)

        symlink = tarfile.TarInfo("link")
        symlink.type = tarfile.SYMTYPE
        symlink.linkname = "/etc/passwd"
        cases.append(symlink)

        hardlink = tarfile.TarInfo("hardlink")
        hardlink.type = tarfile.LNKTYPE
        hardlink.linkname = "app.py"
        cases.append(hardlink)

        fifo = tarfile.TarInfo("pipe")
        fifo.type = tarfile.FIFOTYPE
        cases.append(fifo)

        for member in cases:
            with self.subTest(member=member.name, type=member.type):
                archive = LegacyArchive([member])
                with tempfile.TemporaryDirectory() as target:
                    with self.assertRaises(ValueError):
                        release._safe_extract(archive, target)
                self.assertFalse(archive.called)

    def test_regular_files_and_directories_are_extracted(self):
        with tempfile.TemporaryDirectory() as source, tempfile.TemporaryDirectory() as target:
            package = os.path.join(source, "package.tar.gz")
            with tarfile.open(package, "w:gz") as archive:
                directory = tarfile.TarInfo("felisros-linux/bin")
                directory.type = tarfile.DIRTYPE
                directory.mode = 0o755
                archive.addfile(directory)

                executable = tarfile.TarInfo("felisros-linux/bin/felisros")
                executable.size = len(b"#!/bin/sh\n")
                executable.mode = 0o755
                archive.addfile(executable, io.BytesIO(b"#!/bin/sh\n"))

            with tarfile.open(package, "r:gz") as archive:
                release._safe_extract(archive, target)

            extracted = os.path.join(target, "felisros-linux", "bin", "felisros")
            with open(extracted, "rb") as handle:
                self.assertEqual(handle.read(), b"#!/bin/sh\n")
            if os.name != "nt":
                self.assertTrue(os.stat(extracted).st_mode & 0o100)

    def test_invalid_saved_interval_falls_back_to_default(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "update.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"enabled": True, "interval": "abc"}, handle)
            with mock.patch.object(release, "update_config_path", return_value=path):
                settings = release.load_auto()

        self.assertEqual(settings["interval"], 300)


class PeerInputTests(unittest.TestCase):
    def _response(self, payload):
        response = mock.MagicMock()
        response.__enter__.return_value = io.BytesIO(json.dumps(payload).encode("utf-8"))
        return response

    def test_release_manifest_rejects_non_object_and_missing_digest(self):
        payloads = [[], {"schema": release.SCHEMA, "version": "0.2.0"}]
        for payload in payloads:
            with self.subTest(payload=payload):
                with mock.patch.object(
                    peers.urllib.request, "urlopen", return_value=self._response(payload)
                ):
                    with self.assertRaises(ValueError):
                        peers.fetch_release("http://192.0.2.10:8737")

    def test_beacon_skips_malformed_packets_and_keeps_listening(self):
        beacon = peers.PeerBeacon()
        beacon.local = set()
        beacon.running = True
        valid = {
            "schema": release.SCHEMA,
            "version": "0.2.0",
            "app_port": 8737,
        }
        packets = [
            (peers.MAGIC + b"[]", ("192.0.2.10", 8738)),
            (
                peers.MAGIC + json.dumps(dict(valid, app_port="bad")).encode("utf-8"),
                ("192.0.2.11", 8738),
            ),
            (peers.MAGIC + json.dumps(valid).encode("utf-8"), ("192.0.2.12", 8738)),
        ]

        class FakeSocket:
            def setsockopt(self, *args):
                pass

            def bind(self, *args):
                pass

            def settimeout(self, *args):
                pass

            def recvfrom(self, *args):
                if len(packets) == 1:
                    beacon.running = False
                return packets.pop(0)

        with mock.patch.object(peers.socket, "socket", return_value=FakeSocket()):
            beacon._listen()

        self.assertIn("192.0.2.12", beacon.peers)
        self.assertNotIn("192.0.2.10", beacon.peers)
        self.assertNotIn("192.0.2.11", beacon.peers)


class CheckUpdateTests(unittest.TestCase):
    def test_all_sources_unreachable_is_not_reported_as_success(self):
        with mock.patch.object(peers, "fetch_release", side_effect=OSError("timed out")):
            found = peers.check_update("http://192.0.2.10:1", "0.1.0", [])

        self.assertFalse(found["ok"])
        self.assertFalse(found["available"])
        self.assertEqual(found["checked"], 0)
        self.assertEqual(found["failed"], 1)
        self.assertIn("无法访问任何更新源", found["message"])
        self.assertNotIn("已是最新版本", found["message"])

    def test_missing_source_is_not_reported_as_latest(self):
        found = peers.check_update("", "0.1.0", [])

        self.assertFalse(found["ok"])
        self.assertEqual(found["checked"], 0)
        self.assertIn("未配置更新源", found["message"])

    def test_failed_sources_are_not_counted_as_checked(self):
        manifest = {"schema": release.SCHEMA, "version": "0.1.0", "base_url": "http://a"}
        with mock.patch.object(
            peers, "fetch_release", side_effect=[OSError("down"), manifest]
        ):
            found = peers.check_update("http://a", "0.1.0", [{"base_url": "http://b"}])

        self.assertTrue(found["ok"])
        self.assertFalse(found["available"])
        self.assertEqual(found["checked"], 1)
        self.assertEqual(found["failed"], 1)
        self.assertIn("已检查 1 个", found["message"])

    def test_available_update_reports_source_counts(self):
        manifest = {"schema": release.SCHEMA, "version": "0.2.0", "base_url": "http://a"}
        with mock.patch.object(peers, "fetch_release", return_value=manifest):
            found = peers.check_update("http://a", "0.1.0", [])

        self.assertTrue(found["ok"])
        self.assertTrue(found["available"])
        self.assertEqual(found["checked"], 1)
        self.assertEqual(found["failed"], 0)


class AutoUpdaterTests(unittest.TestCase):
    def test_reconfigure_stops_previous_thread(self):
        updater = peers.AutoUpdater()
        entered = threading.Event()

        def tracked_loop(*args):
            # New implementations capture their stop event; the old implementation
            # read self.stop_event again on every iteration.
            captured = args[1] if len(args) > 1 else None
            entered.set()
            while True:
                stop_event = captured if captured is not None else updater.stop_event
                if stop_event.wait(0.01):
                    return

        settings = {"enabled": True, "interval": 60, "seed": ""}
        with mock.patch.object(release, "save_auto", side_effect=lambda value: dict(value)):
            with mock.patch.object(updater, "_loop", side_effect=tracked_loop):
                updater.configure(settings)
                first = updater.thread
                self.assertTrue(entered.wait(1))
                time.sleep(0.05)
                updater.configure(settings)
                second = updater.thread
                first.join(1)
                self.assertFalse(first.is_alive())
                updater.configure(dict(settings, enabled=False))
                second.join(1)
                self.assertFalse(second.is_alive())


if __name__ == "__main__":
    unittest.main()
