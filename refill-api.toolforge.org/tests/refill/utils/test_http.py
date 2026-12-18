import gzip
import io
import socket
import unittest
from threading import Event
from unittest.mock import Mock, patch

from refill.utils.archivepolicy import DeprecatedArchiveError
from refill.utils.http import CitationHTTP, CitationHTTPError, _is_public
from requests import Response
from requests.exceptions import ConnectionError
from urllib3.response import HTTPResponse


def response(url, status=200, location=None):
    result = Response()
    result.url = url
    result.status_code = status
    if location is not None:
        result.headers["Location"] = location
    result.raw = Mock()
    result.raw.stream.return_value = iter((b"hello",))
    return result


class TestCitationHTTP(unittest.TestCase):
    def setUp(self):
        self.client = CitationHTTP()
        self.addCleanup(self.client._adapter.close)

    def test_nonpublic_address_classes(self):
        for address in (
            "127.0.0.1",
            "10.0.0.1",
            "169.254.1.1",
            "100.64.0.1",
            "224.0.0.1",
            "::1",
            "::ffff:127.0.0.1",
            "fc00::1",
            "fe80::1",
            "2002::1",
            "2001::1",
        ):
            with self.subTest(address=address):
                self.assertFalse(_is_public(address))
        self.assertTrue(_is_public("8.8.8.8"))
        self.assertTrue(_is_public("2606:4700::1111"))

    def test_relative_redirect_does_not_read_body(self):
        first = response("https://example.org/start", 302, "/end")
        last = response("https://example.org/end")
        with patch.object(
            self.client._adapter, "send", side_effect=[first, last]
        ) as send:
            self.assertEqual(self.client.get(first.url).content, b"hello")
        first.raw.stream.assert_not_called()
        first.raw.close.assert_called_once()
        self.assertEqual(send.call_args.args[0].url, last.url)
        self.assertTrue(send.call_args.kwargs["verify"])
        self.assertEqual(send.call_args.kwargs["proxies"], {})

    def test_deprecated_archive_request_is_not_sent(self):
        with patch.object(self.client._adapter, "send") as send:
            with self.assertRaises(DeprecatedArchiveError):
                self.client.get("https://archive.md/abc")
        send.assert_not_called()

    def test_redirect_to_deprecated_archive_is_not_sent(self):
        first = response("https://example.org/source", 302, "https://archive.ph/abc")
        with patch.object(self.client._adapter, "send", side_effect=[first]) as send:
            with self.assertRaises(DeprecatedArchiveError):
                self.client.get(first.url)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(send.call_args.args[0].url, first.url)

    def test_connection_uses_vetted_address_and_preserves_hostname(self):
        from refill.utils.http import _PublicHTTPSConnection

        connection = _PublicHTTPSConnection("example.org", port=443, timeout=1)
        public = ("8.8.8.8", 443)
        entries = [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", address)
            for address in (("127.0.0.1", 443), public)
        ]
        with patch(
            "refill.utils.http.socket.getaddrinfo", return_value=entries
        ) as resolve:
            with patch("refill.utils.http.socket.socket") as create:
                self.assertIs(connection._new_conn(), create.return_value)
        resolve.assert_called_once()
        create.return_value.connect.assert_called_once_with(public)
        self.assertEqual(connection.host, "example.org")

    def test_redirect_to_nonpublic_destination_is_rejected(self):
        first = response(
            "http://example.org/start", 302, "http://blocked.example.org/end"
        )
        original_send = self.client._adapter.send

        def send(request, **options):
            if request.url == first.url:
                return first
            return original_send(request, **options)

        entries = [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("127.0.0.1", 80),
            )
        ]
        with patch.object(self.client._adapter, "send", side_effect=send):
            with patch("refill.utils.http.socket.getaddrinfo", return_value=entries):
                with patch("refill.utils.http.socket.socket") as create:
                    with self.assertRaisesRegex(ConnectionError, "no public address"):
                        self.client.get(first.url)
                    create.assert_not_called()
        first.raw.close.assert_called_once()

    def test_redirect_limit_and_credentials(self):
        with patch.object(
            self.client._adapter,
            "send",
            side_effect=lambda *a, **k: response("https://example.org/", 302, "/"),
        ) as send:
            with self.assertRaisesRegex(CitationHTTPError, "redirect limit"):
                self.client.get("https://example.org/")
            self.assertEqual(send.call_count, 11)
        with patch.object(self.client._adapter, "send") as send:
            with self.assertRaises(CitationHTTPError):
                self.client.get("https://user:pass@example.org/")
            send.assert_not_called()

    def test_tls_certificate_failure_is_fatal(self):
        import ssl

        from requests.exceptions import SSLError

        with (
            patch("refill.utils.http._PublicHTTPSConnection._new_conn"),
            patch("urllib3.connection.ssl_wrap_socket", autospec=True) as wrap,
        ):
            wrap.side_effect = ssl.SSLCertVerificationError("fixture rejected")
            with self.assertRaises(SSLError):
                self.client.get("https://example.org/")
        self.assertEqual(wrap.call_args.kwargs["server_hostname"], "example.org")
        self.assertEqual(
            wrap.call_args.kwargs["ssl_context"].verify_mode, ssl.CERT_REQUIRED
        )

    def test_buffered_metadata_enforces_size_and_closes_response(self):
        url = "https://example.org/metadata"
        rejected = response(url)
        rejected.raw.stream.return_value = iter((b"abcd", b"e"))
        with (
            patch.object(self.client._adapter, "send", return_value=rejected),
            patch("refill.utils.http.MAX_METADATA_BYTES", 4),
        ):
            with self.assertRaisesRegex(CitationHTTPError, "size limit"):
                self.client.get(url)
        rejected.raw.close.assert_called_once()

    def test_buffered_metadata_returns_when_transport_is_delayed(self):
        url = "https://example.org/metadata"
        release = Event()
        closed = Event()
        delayed = response(url)
        delayed.raw.close.side_effect = closed.set

        def send(*args, **kwargs):
            release.wait(3)
            return delayed

        with (
            patch.object(self.client._adapter, "send", side_effect=send),
            patch("refill.utils.http.MAX_METADATA_SECONDS", 0.5),
        ):
            try:
                with self.assertRaisesRegex(CitationHTTPError, "time limit"):
                    self.client.get(url)
                self.assertFalse(closed.is_set())
            finally:
                release.set()
            self.assertTrue(closed.wait(2))

    def test_streaming_response_remains_owned_by_caller(self):
        url = "https://example.org/page"
        streamed = response(url)
        with patch.object(self.client._adapter, "send", return_value=streamed):
            with self.client.get(url, stream=True) as actual:
                self.assertIs(actual, streamed)
                streamed.raw.stream.assert_not_called()
                streamed.raw.close.assert_not_called()
        streamed.raw.close.assert_called_once()

    def test_buffered_metadata_accepts_exact_size_limit(self):
        url = "https://example.org/metadata"
        exact = response(url)
        exact.raw.stream.return_value = iter((b"ab", b"cd"))
        with (
            patch.object(self.client._adapter, "send", return_value=exact),
            patch("refill.utils.http.MAX_METADATA_BYTES", 4),
        ):
            self.assertEqual(self.client.get(url).content, b"abcd")

    def test_buffered_metadata_limits_decompressed_body(self):
        url = "https://example.org/metadata"
        compressed = response(url)
        compressed.raw = HTTPResponse(
            body=io.BytesIO(gzip.compress(b"a" * 4096)),
            headers={"Content-Encoding": "gzip"},
            preload_content=False,
        )
        with (
            patch.object(self.client._adapter, "send", return_value=compressed),
            patch("refill.utils.http.MAX_METADATA_BYTES", 1024),
        ):
            with self.assertRaisesRegex(CitationHTTPError, "size limit"):
                self.client.get(url)
        self.assertTrue(compressed.raw.closed)

    def test_saturated_metadata_readers_do_not_start_transport(self):
        from refill.utils.http import MAX_METADATA_READERS

        readers = self.client._metadata_readers
        for _ in range(MAX_METADATA_READERS):
            self.assertTrue(readers.acquire(blocking=False))
            self.addCleanup(readers.release)
        with (
            patch.object(self.client._adapter, "send") as send,
            patch("refill.utils.http.MAX_METADATA_SECONDS", 0.02),
        ):
            with self.assertRaisesRegex(CitationHTTPError, "time limit"):
                self.client.get("https://example.org/metadata")
        send.assert_not_called()

    def test_thread_constructor_failure_does_not_leak_permit(self):
        from refill.utils.http import MAX_METADATA_READERS

        client = self.client
        with patch(
            "refill.utils.http.Thread", side_effect=RuntimeError("thread failure")
        ):
            with self.assertRaises(RuntimeError):
                client.get("https://example.org")
        acquired = 0
        try:
            for _ in range(MAX_METADATA_READERS):
                self.assertTrue(client._metadata_readers.acquire(blocking=False))
                acquired += 1
            self.assertFalse(client._metadata_readers.acquire(blocking=False))
        finally:
            for _ in range(acquired):
                client._metadata_readers.release()
