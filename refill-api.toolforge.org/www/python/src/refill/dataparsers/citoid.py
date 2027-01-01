import re
from urllib.parse import quote_plus

from ..models import Citation
from ..utils import session
from .title import is_source_title


class Citoid:
    ENDPOINT = "https://en.wikipedia.org/api/rest_v1/data/citation"
    MAPPING = {
        "default": {
            "url": "url",
            "title": "title",
            "author": "authors",
            "editor": "editors",
            "publisher": "publisher",
            "date": "date",
            "volume": "volume",
            "issue": "issue",
            "pages": "pages",
            "PMID": "pmid",
            "PMCID": "pmc",
            "DOI": "doi",
            "libraryCatalog": "via",
            "websiteTitle": "website",
        },
        "bookSection": {
            "title": "chapter",
            "bookTitle": "title",
        },
        "journalArticle": {
            "publicationTitle": "journal",
        },
    }
    UNSUPPORTED_DOMAINS = [
        "jstor.org",
        "www.jstor.org",
    ]

    BADDATA = (
        "browse publications",
        "central authentication service",
        "zbmath - the first resource for mathematics",
        "mr: matches for:",
        "log in",
        "sign in",
        "bookmarkable url intermediate page",
        "shibboleth authentication request",
        "domain for sale",
        "website for sale",
        "domain is for sale",
        "website is for sale",
        "lease this domain",
        "domain available",
        "metatags",
        "an error occurred",
        "user cookie",
        "cookies disabled",
        "page not found",
        "411 error",
        "url not found",
        "limit exceeded",
        "error page",
        "eu login",
        "bad gateway",
        "captcha",
        "view pdf",
        "wayback machine",
        "does not exist",
        "subscribe to read",
        "wiley online library",
        "pagina is niet gevonden",
        "zoeken in over na",
        "na een 404",
        "404 error",
        "account suspended",
        "error 404",
        "ezproxy",
        "ebscohost login",
        "404 - not found",
        "404!",
        "temporarily unavailable",
        "has expired",
        "not longer available",
        "article expired",
        "openid transaction in progress",
        "download limit exceeded",
        "internet archive wayback machine",
        "url（アドレス）が変わりました",
        "404エラ",
        "お探しのページは見つかりませんでした",
        "privacy settings",
        "cookie settings",
        "webcite query",
        "ой!",
        "untitled-1",
        "untitled-2",
        "untitled-3",
        "untitled-4",
        "untitled-5",
        "untitled-6",
        "untitled-7",
        "untitled-8",
        "untitled-9",
        "are you a robot",
        "aanmelden of registreren om te bekijken",
        "register to view",
        "being redirected",
        "aanmelden bij facebook",
        "einloggen",
        "the times & the sunday times",
        "login • instagram",
        "subscriber to read",
        "has now officially closed",
        "an error has occured",
        "an error has occurred",
        "youtube, a google company",
        "seite nicht gefunden",
        "página no encontrada",
        "الصفحة غير موجودة",
        "找不到网页",
        "страница не найдена",
        "page non trouvée",
        "an error occured",
        "compare payday loans",
        "find the best loan deal",
        "..::.. error",
        "pagina inicia",
        "help center - the arizona republic",
        "404 error",
        "404 - url invalid",
        "404. that's an error",
        "404 - page not found",
        "página não existe",
        "this is not the page you requested",
        "page not found",
        "404 - -",
        "sex cams",
        "404 &#124;",
        "missing page",
        "404 - file or directory not found",
        "错误页面",
        "404 page -",
        "404: page not found",
        "404: page not found",
        "404 error",
        "404 |",
        "页面不存在",
        "de pagina is niet gevonden",
        "404 -",
        "stranica nije pronađena",
        "404 page",
        "404. the page",
        "wasn't found on this server",
        "404. the url",
        "shieldsquare",
        "404 not found",
        "404页面",
        "sign up | linkedin",
        "the-star.co.kr",
        "connecting to the itunes store",
        "500 internal server error",
        "domainmarket.com",
        "bluehost.com",
        "unknown",
        "missing",
        "arxiv e-prints",
        "arxiv mathematics e-prints",
        "ssrn electronic journal",
        "dissertations available from proquest",
        "ebscohost login",
        "library login",
        "google groups",
        "sciencedirect",
        "cur_title",
        "wordpress › error",
        "ssrn temporarily unavailable",
        "log in - proquest",
        "shibboleth authentication request",
        "nookmarkable url intermediate page",
        "google books",
        "rte.ie",
        "loading",
        "google book",
        "the article you have been looking for has expired and is not longer available on our system. this is due to newswire licensing terms.",
        "openid transaction in progress",
        "download limit exceeded",
        "privacy settings",
        "untitled-1",
        "untitled-2",
        "professional paper",
        "zbmath",
        "theses and dissertations available from proquest",
        "proquest ebook central",
        "report",
        "bloomberg - are you a robot?",
        "page not found",
        "free live sex cams",
        "breaking news, analysis, politics, blogs, news photos, video, tech reviews",
        "breaking news, analysis, politics, blogs, news photos, video, tech reviews - time.com",
        "redirect notice",
        "oxford music online",
        "trove - archived webpage",
        "pagina inicia",
        "404 not found",
        "404页面",
        "sign up",
        "index of /home",
        "usa today - today's breaking news, us & world news",
        "403 unauthorized",
        "404错误",
        "internal server error",
        "error",
        "404",
        "error - lexisnexis® publisher",
        "optica publishing group",
        "validate user",
    )

    def apply(self, citation: Citation) -> Citation:
        if "url" not in citation or "parsedUrl" not in citation.raw:
            return citation

        if citation.raw["parsedUrl"].netloc in Citoid.UNSUPPORTED_DOMAINS:
            return citation

        action = Citoid.ENDPOINT + "/mediawiki/" + quote_plus(citation.url)
        response = session.get(action)
        if response.status_code != 200:
            return citation
        try:
            items = response.json()
        except ValueError:
            return citation

        if not isinstance(items, list) or not items or not isinstance(items[0], dict):
            return citation
        data = items[0]
        item_type = data.get("itemType")
        if not isinstance(item_type, str) or not item_type.strip():
            return citation
        if not citation.isOriginal("type"):
            citation.type = item_type

        mapping = {**Citoid.MAPPING["default"], **Citoid.MAPPING.get(item_type, {})}
        if item_type == "bookSection":

            def usable_title(value):
                return (
                    is_source_title(value)
                    and value.strip().casefold() not in self.BADDATA
                    and not any(token in value for token in ("�", "{{", "}}"))
                    and value.strip() not in (citation.url, data.get("url"))
                )

            book_types = {"book", "manuscript", "bookSection"}
            has_book = usable_title(data.get("bookTitle")) or (
                citation.type in book_types
                and citation.isOriginal("type")
                and citation.isOriginal("title")
                and bool(citation.title)
            )
            explicit_nonbook_title = citation.isOriginal(
                "title"
            ) and not citation.isOriginal("type")
            if (
                citation.type not in book_types
                or not has_book
                or explicit_nonbook_title
            ):
                # Use the chapter as a web title when the container is unknown.
                if not citation.isOriginal("type"):
                    citation.type = "webpage"
                mapping.pop("bookTitle", None)
                if citation.type in book_types:
                    mapping.pop("title", None)
                else:
                    mapping["title"] = "title"
            # A valid explicit book title wins over a provider title.
        for remote, field in mapping.items():
            value = data.get(remote)
            if value is None or citation.isOriginal(field):
                continue
            flat = self._text_for_validation(value)
            if flat is None or any(token in flat for token in ("�", "{{", "}}")):
                continue
            if field in {"title", "chapter"} and (
                not is_source_title(value)
                or value.strip().casefold() in self.BADDATA
                or value.strip() in (citation.url, data.get("url"))
            ):
                continue
            if field == "pmc" and isinstance(value, str):
                # Citoid sometimes returns the PMCID with its "PMC" prefix and sometimes without it, but {{Cite journal}}'s |pmc= expects the bare number.
                # https://phabricator.wikimedia.org/T448701
                value = re.sub(r"^\s*PMC", "", value, flags=re.IGNORECASE)
            try:
                citation[field] = value
                if field == "title":
                    citation.raw.pop("html_title", None)
            except ValueError:
                # A malformed field should not discard other usable metadata.
                continue
        return citation

    @staticmethod
    def _text_for_validation(value):
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            components = []
            for name in value:
                if isinstance(name, str):
                    components.append(name)
                elif isinstance(name, list) and all(
                    isinstance(part, str) for part in name
                ):
                    components.extend(name)
                else:
                    return None
            return "".join(components)
        return None
