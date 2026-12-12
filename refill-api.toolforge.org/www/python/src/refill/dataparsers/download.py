import socket
import threading

from bs4 import BeautifulSoup
from requests.exceptions import SSLError

from ..models import Citation
from ..utils import session
from ..utils.encoding import declared_charset
from ..utils.errors import FetchError

# The session timeout applies to each socket read, so a server that keeps
# trickling bytes can hold a download open forever. Bound the whole body.
MAX_DOWNLOAD_SECONDS = 30
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024


class Download:
    def __init__(self):
        pass

    def apply(self, citation: Citation) -> Citation:
        """Apply the data parser on the Citation
        Keep in mind that data parsers transform the Citation
        in place.
        """

        if "url" not in citation:
            return citation

        try:
            response = session.get(citation.url, stream=True)
        except SSLError:
            raise FetchError(
                citation.url,
                {
                    "type": "SSLError",
                },
            )

        # Only a response for the original URL is evidence about its status.
        # A later parser may replace citation.url (for example, an archive URL).
        citation.raw["url_status_observation"] = (
            citation.url,
            getattr(response, "url", None),
            response.status_code,
        )
        if response.status_code != 200:
            response.close()
            return citation

        outcome = {}

        def read_body():
            try:
                outcome["body"] = response.raw.read(
                    MAX_DOWNLOAD_BYTES, decode_content=True
                )
            except Exception as e:
                outcome["error"] = e

        # A blocked socket read can't be interrupted, so read in a helper
        # thread and stop waiting for it once the deadline passes.
        reader = threading.Thread(target=read_body, daemon=True)
        reader.start()
        reader.join(MAX_DOWNLOAD_SECONDS)
        if reader.is_alive():
            connection = getattr(response.raw, "_connection", None)
            sock = getattr(connection, "sock", None)
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            raise FetchError(citation.url, {"type": "Timeout"})
        response.close()
        if "error" in outcome:
            raise outcome["error"]

        response._content = outcome["body"]
        response._content_consumed = True

        citation.raw["downloaded"] = response
        citation.raw["soup"] = BeautifulSoup(
            response.content, "html.parser", from_encoding=declared_charset(response)
        )

        return citation
