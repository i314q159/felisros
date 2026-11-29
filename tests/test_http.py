import io
import unittest
from unittest import mock

from app import Handler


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
