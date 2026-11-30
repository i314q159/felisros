import re
import unittest

from core import service


class ServiceCommandTests(unittest.TestCase):
    def test_start_command_opens_browser_by_default(self):
        command = service.start_command("/home/robot/.local/bin/felisros", 9000)

        self.assertIn("felisros --port 9000", command)
        self.assertNotIn("felisros --no-browser --port", command)

    def test_pattern_matches_new_and_legacy_launches(self):
        current = "python3 /home/robot/.local/share/felisros/app/app.py --port 8737"
        legacy = (
            "python3 /home/robot/.local/share/felisros/app/app.py "
            "--no-browser --port 8737"
        )
        unrelated = "python3 /home/robot/web/app.py --port 8080"

        self.assertTrue(re.search(service.PATTERN, current))
        self.assertTrue(re.search(service.PATTERN, legacy))
        self.assertFalse(re.search(service.PATTERN, unrelated))


if __name__ == "__main__":
    unittest.main()
