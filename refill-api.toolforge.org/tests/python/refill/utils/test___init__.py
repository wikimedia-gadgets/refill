import unittest
from unittest.mock import patch

from refill.utils import Parser, Utils, session
from refill.utils.http import CitationHTTP
from refill.utils.parser import Parser as ParserImpl
from refill.utils.useragent import USER_AGENT
from refill.utils.utils import Utils as UtilsImpl


class TestUtilsPackage(unittest.TestCase):
    def test_parser_and_utils_are_reexported(self):
        self.assertIs(Parser, ParserImpl)
        self.assertIs(Utils, UtilsImpl)

    def test_session_uses_default_timeout_and_user_agent(self):
        with patch.object(session._adapter, "send") as send:
            send.return_value.is_redirect = False
            session.get("https://example.org/", stream=True)

        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["timeout"], (5, 10))
        self.assertEqual(send.call_args.args[0].headers["User-Agent"], USER_AGENT)
        self.assertEqual(session.headers["User-Agent"], USER_AGENT)

    def test_session_is_citation_http_client(self):
        self.assertIsInstance(session, CitationHTTP)
