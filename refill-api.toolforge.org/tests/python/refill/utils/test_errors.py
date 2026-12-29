import unittest

from refill.utils.errors import (
    ErrorPageError,
    FetchError,
    HomepageRedirectError,
    NotFoundError,
    NoTitleError,
    UnknownError,
)


class TestErrors(unittest.TestCase):
    def test_errors_keep_url_and_type(self):
        for error_class, error_type in (
            (NotFoundError, "notfound"),
            (NoTitleError, "notitle"),
            (ErrorPageError, "errorpage"),
            (HomepageRedirectError, "homepageredir"),
            (UnknownError, "unknown"),
        ):
            with self.subTest(error_class=error_class):
                error = error_class("https://example.org")
                self.assertEqual(str(error), "https://example.org")
                self.assertEqual(error.type, error_type)

    def test_fetch_error_retains_details(self):
        error = FetchError("https://example.org", {"type": "SSLError"})
        self.assertEqual(str(error), "https://example.org")
        self.assertEqual(error.type, "fetcherror")
        self.assertEqual(error.info, {"type": "SSLError"})

    def test_fetch_errors_do_not_share_default_details(self):
        first = FetchError("https://example.org")
        first.info["type"] = "SSLError"
        self.assertEqual(FetchError("https://example.com").info, {})
