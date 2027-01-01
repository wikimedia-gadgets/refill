"""HTTP transport for untrusted citation URLs."""

import ipaddress
import socket
import time
from concurrent.futures import Future
from threading import BoundedSemaphore, Thread
from urllib.parse import urljoin, urlsplit

from requests import Request, RequestException
from requests.adapters import HTTPAdapter
from requests.utils import default_headers
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError

from .archivepolicy import reject_deprecated_archive
from .useragent import USER_AGENT

CONNECT_TIMEOUT = 5
READ_TIMEOUT = 10
MAX_REDIRECTS = 10
MAX_METADATA_SECONDS = 30
MAX_METADATA_BYTES = 2 * 1024 * 1024
MAX_METADATA_READERS = 10
IPV6_GLOBAL_UNICAST = ipaddress.ip_network("2000::/3")


class CitationHTTPError(RequestException):
    """A URL violates the outbound citation policy."""


def _is_public(address):
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip not in IPV6_GLOBAL_UNICAST or ip.sixtofour or ip.teredo:
            return False
    return ip.is_global and not ip.is_multicast


class _PublicConnection:
    # Overrides urllib3's private _new_conn() and reads its private attributes (urllib3 2.8.0). If an upgrade renames them, the public-address check is silently skipped. Recheck on upgrade.
    def _new_conn(self):
        deadline = time.monotonic() + self.timeout
        try:
            addresses = socket.getaddrinfo(
                self._dns_host, self.port, type=socket.SOCK_STREAM
            )
        except OSError as error:
            raise NewConnectionError(self, "Could not resolve citation host") from error

        public = [entry for entry in addresses if _is_public(entry[4][0])]
        if not public:
            raise NewConnectionError(self, "Citation host has no public address")
        last_error = None
        for family, kind, protocol, _, address in public:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            connection = socket.socket(family, kind, protocol)
            try:
                for option in self.socket_options or ():
                    connection.setsockopt(*option)
                connection.settimeout(remaining)
                if self.source_address:
                    connection.bind(self.source_address)
                # Do not resolve the hostname again after validation.
                connection.connect(address)
            except OSError as error:
                last_error = error
                connection.close()
            else:
                return connection
        if isinstance(last_error, TimeoutError) or time.monotonic() >= deadline:
            raise ConnectTimeoutError(
                self, "Citation connection timed out"
            ) from last_error
        raise NewConnectionError(
            self, "Could not connect to citation host"
        ) from last_error


class _PublicHTTPConnection(_PublicConnection, HTTPConnection):
    pass


class _PublicHTTPSConnection(_PublicConnection, HTTPSConnection):
    pass


# urllib3 pools build connections from ConnectionCls.
class _PublicHTTPPool(HTTPConnectionPool):
    ConnectionCls = _PublicHTTPConnection


class _PublicHTTPSPool(HTTPSConnectionPool):
    ConnectionCls = _PublicHTTPSConnection


class _PublicAdapter(HTTPAdapter):
    # Relies on requests and urllib3 internals (pool_classes_by_scheme). If they change, the public-address check is silently skipped. Recheck on upgrade.
    def init_poolmanager(self, connections, maxsize, block=False, **kwargs):
        super().init_poolmanager(connections, maxsize, block=block, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            "http": _PublicHTTPPool,
            "https": _PublicHTTPSPool,
        }


class CitationHTTP:
    """GET requests without shared cookies or implicit proxy configuration."""

    def __init__(self):
        self.headers = default_headers()
        self.headers["User-Agent"] = USER_AGENT
        self._adapter = _PublicAdapter(pool_connections=20, pool_maxsize=10)
        self._metadata_readers = BoundedSemaphore(MAX_METADATA_READERS)

    def get(self, url, *, headers=None, params=None, stream=False):
        if stream:
            return self._get_response(url, headers=headers, params=params)

        deadline = time.monotonic() + MAX_METADATA_SECONDS
        if not self._metadata_readers.acquire(timeout=MAX_METADATA_SECONDS):
            raise CitationHTTPError("Metadata retrieval exceeded its time limit")
        result = Future()

        def read_metadata():
            try:
                with self._get_response(
                    url, headers=headers, params=params, deadline=deadline
                ) as response:
                    self._read_metadata_body(response, deadline)
                result.set_result(response)
            except Exception as error:
                result.set_exception(error)
            finally:
                self._metadata_readers.release()

        try:
            reader = Thread(target=read_metadata, daemon=True, name="citation-metadata")
            reader.start()
        except Exception:
            self._metadata_readers.release()
            raise
        # A caller timeout does not cancel blocked DNS or socket work; keep the reader slot until the worker exits.
        try:
            return result.result(timeout=max(0, deadline - time.monotonic()))
        except TimeoutError as error:
            raise CitationHTTPError(
                "Metadata retrieval exceeded its time limit"
            ) from error

    @staticmethod
    def _read_metadata_body(response, deadline):
        body = bytearray()
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if time.monotonic() >= deadline:
                raise CitationHTTPError("Metadata retrieval exceeded its time limit")
            if len(body) + len(chunk) > MAX_METADATA_BYTES:
                raise CitationHTTPError("Metadata response exceeded its size limit")
            body.extend(chunk)
        if time.monotonic() >= deadline:
            raise CitationHTTPError("Metadata retrieval exceeded its time limit")
        response._content = bytes(body)
        response._content_consumed = True

    def _get_response(self, url, *, headers, params, deadline=None):
        request_headers = self.headers.copy()
        request_headers.update(headers or {})
        for hop in range(MAX_REDIRECTS + 1):
            request = Request(
                "GET", url, headers=request_headers, params=params
            ).prepare()
            params = None
            parts = urlsplit(request.url)
            if parts.scheme not in {"http", "https"} or not parts.hostname:
                raise CitationHTTPError("Citation URL must use HTTP or HTTPS")
            if parts.username is not None or parts.password is not None:
                raise CitationHTTPError("Credentials are not allowed in citation URLs")
            reject_deprecated_archive(request.url)
            timeout = (CONNECT_TIMEOUT, READ_TIMEOUT)
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CitationHTTPError(
                        "Metadata retrieval exceeded its time limit"
                    )
                timeout = (
                    min(CONNECT_TIMEOUT, remaining),
                    min(READ_TIMEOUT, remaining),
                )
            response = self._adapter.send(
                request,
                stream=True,
                timeout=timeout,
                verify=True,
                proxies={},
            )
            if response.is_redirect:
                with response:
                    if hop == MAX_REDIRECTS:
                        raise CitationHTTPError(
                            "Citation URL exceeded the redirect limit"
                        )
                    url = urljoin(response.url, response.headers["Location"])
                    # Never forward caller-supplied authentication to another origin.
                    request_headers.pop("Authorization", None)
                    request_headers.pop("Cookie", None)
                continue
            return response
        raise AssertionError("Unreachable redirect loop")
