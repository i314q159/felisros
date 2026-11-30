import io
import unittest
from unittest import mock

import app
from app import Handler


class StaticRouteTests(unittest.TestCase):
    def _handler(self, path):
        handler = object.__new__(Handler)
        handler.path = path
        handler.send_json = mock.Mock()
        handler.send_file = mock.Mock()
        return handler

    def test_cross_drive_path_returns_403_instead_of_crashing(self):
        handler = self._handler("/C:/Windows/win.ini")

        with mock.patch(
            "app.os.path.commonpath",
            side_effect=ValueError("Paths don't have the same drive"),
        ):
            Handler.do_GET(handler)

        handler.send_json.assert_called_once()
        self.assertEqual(handler.send_json.call_args.args[1], 403)
        handler.send_file.assert_not_called()

    def test_static_file_within_web_root_is_served(self):
        handler = self._handler("/app.js")

        Handler.do_GET(handler)

        handler.send_file.assert_called_once()
        handler.send_json.assert_not_called()


class ApplyUpdateCliTests(unittest.TestCase):
    def test_apply_update_passes_configured_port(self):
        with mock.patch("app.setup_runtime_logs"):
            with mock.patch("app.release.load_auto", return_value={}):
                with mock.patch(
                    "app.capabilities.CAPABILITIES", {"local_update": True}
                ):
                    with mock.patch(
                        "app.peers.check_update",
                        return_value={
                            "available": True,
                            "seed": "http://192.0.2.1:8737",
                            "sha256": "abc",
                        },
                    ):
                        with mock.patch(
                            "app.peers.apply_update", return_value={"ok": True}
                        ) as apply_update:
                            code = app.main(
                                ["--apply-update", "--update-seed", "http://seed", "--port", "9000"]
                            )

        self.assertEqual(code, 0)
        self.assertEqual(apply_update.call_args.kwargs["port"], 9000)


class PostBoundaryTests(unittest.TestCase):
    def _handler(self, body, length):
        handler = object.__new__(Handler)
        handler.path = "/api/peers/probe"
        handler.headers = {"Content-Length": str(length)}
        handler.rfile = io.BytesIO(body)
        handler.send_json = mock.Mock()
        handler.fail = mock.Mock()
        return handler

    def test_json_array_is_rejected_before_route_handlers(self):
        handler = self._handler(b"[]", 2)

        Handler.do_POST(handler)

        handler.fail.assert_called_once()
        handler.send_json.assert_not_called()

    def test_invalid_json_returns_a_client_error(self):
        handler = self._handler(b"{broken", 8)

        Handler.do_POST(handler)

        handler.fail.assert_called_once()
        handler.send_json.assert_not_called()

    def test_invalid_content_length_returns_a_client_error(self):
        handler = self._handler(b"", "not-a-number")

        Handler.do_POST(handler)

        handler.fail.assert_called_once()
        handler.send_json.assert_not_called()

    def test_oversized_body_is_rejected_without_reading_it(self):
        handler = self._handler(b"{}", Handler.max_body_bytes + 1)
        handler.rfile = mock.Mock()

        Handler.do_POST(handler)

        handler.rfile.read.assert_not_called()
        handler.send_json.assert_called_once()
        self.assertEqual(handler.send_json.call_args.args[1], 413)
        self.assertTrue(handler.send_json.call_args.kwargs["close"])


if __name__ == "__main__":
    unittest.main()
