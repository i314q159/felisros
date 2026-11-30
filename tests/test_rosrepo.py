import unittest

from core import rosrepo


class ExistingRosSourceTests(unittest.TestCase):
    def test_official_deb_line_with_options_is_recognized(self):
        text = (
            "###FILE /etc/apt/sources.list\n"
            "deb [arch=amd64 signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] "
            "http://packages.ros.org/ros2/ubuntu noble main\n"
        )

        found = rosrepo.existing("noble", text)

        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["url"], "http://packages.ros.org/ros2/ubuntu")

    def test_single_token_options_are_skipped(self):
        text = (
            "###FILE /etc/apt/sources.list.d/ros.list\n"
            "deb [arch=amd64] http://packages.ros.org/ros2/ubuntu noble main\n"
        )

        found = rosrepo.existing("noble", text)

        self.assertEqual(found[0]["url"], "http://packages.ros.org/ros2/ubuntu")

    def test_deb822_source_is_recognized(self):
        text = (
            "###FILE /etc/apt/sources.list.d/ros2.sources\n"
            "Types: deb\n"
            "URIs: http://packages.ros.org/ros2/ubuntu\n"
            "Suites: noble\n"
            "Components: main\n"
        )

        found = rosrepo.existing("noble", text)

        self.assertEqual(found[0]["url"], "http://packages.ros.org/ros2/ubuntu")

    def test_own_file_is_ignored(self):
        text = (
            "###FILE /etc/apt/sources.list.d/felisros.list\n"
            "deb [arch=amd64 signed-by=/usr/share/keyrings/felisros-ros.gpg] "
            "https://mirrors.ustc.edu.cn/ros2/ubuntu noble main\n"
        )

        self.assertEqual(rosrepo.existing("noble", text), [])

    def test_unclosed_options_are_skipped(self):
        text = (
            "###FILE /etc/apt/sources.list\n"
            "deb [arch=amd64 http://packages.ros.org/ros2/ubuntu noble main\n"
        )

        self.assertEqual(rosrepo.existing("noble", text), [])


if __name__ == "__main__":
    unittest.main()
