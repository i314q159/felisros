import os
import tarfile
import tempfile
import unittest
import zipfile
from unittest import mock

import build


class BuildArchiveModeTests(unittest.TestCase):
    def test_archives_keep_executable_bits(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch.object(build, "OUT", directory):
                tarball = build.build()
            archive_zip = os.path.join(directory, build.NAME + ".zip")

            expected = {
                "felisros-linux/install.sh": 0o755,
                "felisros-linux/uninstall.sh": 0o755,
                "felisros-linux/bin/felisros": 0o755,
                "felisros-linux/app/app.py": 0o644,
            }
            with tarfile.open(tarball, "r:gz") as archive:
                for name, mode in expected.items():
                    with self.subTest(format="tar", name=name):
                        self.assertEqual(archive.getmember(name).mode, mode)

            with zipfile.ZipFile(archive_zip) as archive:
                for name, mode in expected.items():
                    with self.subTest(format="zip", name=name):
                        info = archive.getinfo(name)
                        self.assertEqual((info.external_attr >> 16) & 0o777, mode)


if __name__ == "__main__":
    unittest.main()
