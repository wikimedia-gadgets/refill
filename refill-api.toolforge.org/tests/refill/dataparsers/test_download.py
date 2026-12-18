import io
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from refill.dataparsers import Download
from refill.models import Citation
from refill.utils.errors import FetchError
from requests import Response
from requests.exceptions import SSLError
from urllib3 import HTTPResponse


def make_response(status_code, body=b""):
    response = Response()
    response.status_code = status_code
    response.raw = HTTPResponse(
        body=io.BytesIO(body), preload_content=False, status=status_code
    )
    return response


class DripHandler(BaseHTTPRequestHandler):
    """Sends a never-ending body slowly enough to defeat per-read timeouts"""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        try:
            self.wfile.write(b"<title>Slow</title>")
            for _ in range(300):
                self.wfile.flush()
                time.sleep(0.1)
                self.wfile.write(b" ")
        except OSError:
            pass

    def log_message(self, *args):
        pass


class TestDownload(unittest.TestCase):
    @patch("refill.dataparsers.download.session.get")
    def test_success_stores_response_and_parsed_html(self, get):
        get.return_value = make_response(200, b"<title>Hello</title>")
        get.return_value.url = "https://example.org/final"
        citation = Citation(url="http://example.org")
        self.assertIs(Download().apply(citation), citation)
        self.assertEqual(
            citation.raw["downloaded_urls"],
            ("http://example.org", "https://example.org/final"),
        )
        self.assertIs(citation.raw["downloaded"], get.return_value)
        self.assertEqual(citation.raw["soup"].title.string, "Hello")
        get.assert_called_once_with(citation.url, stream=True)

    @patch("refill.dataparsers.download.MAX_DOWNLOAD_BYTES", 10)
    @patch("refill.dataparsers.download.session.get")
    def test_oversized_body_is_truncated(self, get):
        get.return_value = make_response(200, b"<title>Hello</title>")
        citation = Citation(url="https://example.org")
        Download().apply(citation)
        self.assertEqual(citation.raw["downloaded"].content, b"<title>Hel")

    @patch("refill.dataparsers.download.MAX_DOWNLOAD_SECONDS", 0.5)
    @patch("refill.utils.http._is_public", return_value=True)
    def test_slowly_dripping_body_times_out(self, _public):
        server = ThreadingHTTPServer(("127.0.0.1", 0), DripHandler)
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = "http://127.0.0.1:%d/" % server.server_address[1]

        started = time.monotonic()
        with self.assertRaises(FetchError) as caught:
            Download().apply(Citation(url=url))
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(caught.exception.info, {"type": "Timeout"})

    @patch("refill.dataparsers.download.session.get")
    def test_non_success_leaves_citation_unchanged(self, get):
        get.return_value = make_response(404)
        citation = Citation(url="https://example.org")
        Download().apply(citation)
        self.assertNotIn("downloaded", citation.raw)
        self.assertNotIn("downloaded_urls", citation.raw)

    @patch(
        "refill.dataparsers.download.session.get",
        side_effect=SSLError("bad certificate"),
    )
    def test_ssl_failure_has_url_and_error_type(self, get):
        with self.assertRaises(FetchError) as caught:
            Download().apply(Citation(url="https://example.org"))
        self.assertEqual(str(caught.exception), "https://example.org")
        self.assertEqual(caught.exception.info, {"type": "SSLError"})

    @patch("refill.dataparsers.download.session.get")
    def test_missing_url_does_not_fetch(self, get):
        Download().apply(Citation())
        get.assert_not_called()

    @patch("refill.dataparsers.download.session.get")
    def test_failed_body_read_does_not_record_downloaded_urls(self, get):
        get.return_value = make_response(200)
        citation = Citation(url="https://example.org")
        with patch.object(
            get.return_value.raw, "read", side_effect=OSError("read failed")
        ):
            with self.assertRaises(OSError):
                Download().apply(citation)
        self.assertNotIn("downloaded_urls", citation.raw)
