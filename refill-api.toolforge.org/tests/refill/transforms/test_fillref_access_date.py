from datetime import date
from io import BytesIO
from unittest.mock import Mock, patch

from refill.dataparsers import Download
from refill.transforms import FillRef
from refill.utils import Utils
from requests import Response
from urllib3 import HTTPResponse

from ._helpers import ContextTestCase


class TestFillRefAccessDate(ContextTestCase):
    def test_access_date_tracks_successfully_fetched_urls(self):
        source = "https://example.org/a"
        target = "https://example.org/redirect-target"
        other = "https://example.net/metadata-only"
        for status, preference, final_url, expected in (
            (200, True, source, "|accessdate=2026-01-15"),
            (200, True, target, "|accessdate=2026-01-15"),
            (200, True, other, ""),
            (403, True, source, ""),
            (200, False, source, ""),
        ):
            with self.subTest(
                status=status, preference=preference, final_url=final_url
            ):
                response = Response()
                response.status_code = status
                response.url = target
                response.raw = HTTPResponse(
                    body=BytesIO(b"<title>Source</title>"), preload_content=False
                )
                provider = Mock()

                def supply_url(citation):
                    citation.url = final_url

                provider.apply.side_effect = supply_url
                self.context.setPreferences({"addAccessDates": preference})
                with (
                    patch(
                        "refill.transforms.fillref.DefaultChain", [Download(), provider]
                    ),
                    patch(
                        "refill.dataparsers.download.session.get", return_value=response
                    ) as get,
                    patch("refill.transforms.fillref.date") as clock,
                ):
                    clock.today.return_value = date(2026, 1, 15)
                    result = self.apply(
                        FillRef(self.context), f"<ref>[{source} Example]</ref>"
                    )
                get.assert_called_once_with(source, stream=True)
                self.assertEqual(
                    Utils.unmarkWikicode(result),
                    f"<ref>{{{{Cite web|url={final_url}|title=Example{expected}"
                    + "}}</ref>",
                )

    def test_existing_access_date_survives_a_successful_fetch(self):
        url = "https://example.org/article"
        self.context.setPreferences({"addAccessDates": True})
        for field in ("accessdate", "access-date"):
            with self.subTest(field=field):
                response = Response()
                response.status_code = 200
                response.url = url
                response.raw = HTTPResponse(
                    body=BytesIO(b"<title>Source</title>"), preload_content=False
                )
                reference = (
                    "{{Cite web|url="
                    + url
                    + "|title=Example|"
                    + field
                    + "=2024-01-02}}"
                )
                with (
                    patch("refill.transforms.fillref.DefaultChain", [Download()]),
                    patch("refill.utils.session.get", return_value=response),
                ):
                    result = self.apply(
                        FillRef(self.context), f"<ref>{reference}</ref>"
                    )
                self.assertEqual(
                    Utils.unmarkWikicode(result),
                    "<ref>{{Cite web|url=" + url + "|title=Example"
                    "|accessdate=2024-01-02}}</ref>",
                )
