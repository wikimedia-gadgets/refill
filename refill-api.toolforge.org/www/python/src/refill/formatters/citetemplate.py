from mwparserfromhell.nodes.template import Template

from ..models import Citation, Context
from ..utils import Utils
from .formatter import Formatter


class CiteTemplate(Formatter):
    ORDER = [
        "url",
        "archiveurl",
        "deadurl",
        "title",
        "authors",
        "editors",
        "date",
        "year",
        "archivedate",
        "publisher",
        "website",
        "journal",
        "volume",
        "issue",
        "pages",
        "accessdate",
        "via",
        "doi",
        "pmid",
        "pmc",
        "arxiv",
    ]

    """
    Fallback citation templates to use, in case
    MediaWiki:Citoid-template-type-map.json does not
    exist on the wiki.

    Keep a minimal list of common citation templates
    that are almost available on all Wikipedias (we are
    not considering other WMF projects here).
    """
    TEMPLATE_FALLBACK = {
        "webpage": "Cite web",
        "bookSection": "Cite book",
        "book": "Cite book",
        "manuscript": "Cite book",
        "magazineArticle": "Cite news",
        "newspaperArticle": "Cite news",
        "default": "Cite web",
        "journalArticle": "Cite journal",
    }

    def __init__(self, ctx: Context = None):
        super().__init__(ctx)

    @staticmethod
    def template_name(citation: Citation):
        return CiteTemplate.TEMPLATE_FALLBACK.get(
            citation.type, CiteTemplate.TEMPLATE_FALLBACK["default"]
        )

    def format(self, citation: Citation):
        template = Template(self.template_name(citation))

        for fragment in CiteTemplate.ORDER:
            func = getattr(self, "_fragment_" + fragment, None)
            if func:
                func(template, citation)
            elif fragment in citation:
                template.add(fragment, str(citation[fragment]))

        return str(template)

    def _fragment_date(self, template, citation, field="date"):
        fmt = self._ctx.getDateFormat()
        if field in citation:
            page = self._ctx.getPage()
            lang = "en" if not page else page.site.lang
            template.add(field, Utils.formatDate(citation[field], lang, fmt))

    def _fragment_archivedate(self, template, citation):
        self._fragment_date(template, citation, field="archivedate")

    def _fragment_accessdate(self, template, citation):
        # A generated access date belongs to a URL.
        if "url" in citation or citation.isOriginal("accessdate"):
            self._fragment_date(template, citation, field="accessdate")

    def _fragment_deadurl(self, template, citation):
        if "archiveurl" not in citation:
            return
        if citation.isOriginal("deadurl") or citation.deadurl:
            status = "dead" if citation.deadurl else "live"
        else:
            requested, final, code = citation.raw.get(
                "url_status_observation", (None, None, None)
            )
            # Redirects and transient errors do not establish URL status.
            from ..utils.urlstatus import same_url, usable_live_page

            same_source = same_url(requested, citation.url) and same_url(
                final, citation.url
            )
            if (
                same_source
                and code == 200
                and usable_live_page(citation.raw.get("soup"))
            ):
                status = "live"
            elif same_source and code in (404, 410):
                status = "dead"
            else:
                # CS1 defaults to dead when an archive is present. Omitting
                # url-status would therefore still assert an unknown status.
                from ..utils.errors import UnknownArchiveStatusError

                raise UnknownArchiveStatusError(citation.url)
        template.add("url-status", status)

    def _fragment_authors(self, template, citation, field="authors"):
        para = "editor" if field == "editors" else "author"
        multiprefix = "editor-" if field == "editors" else ""

        names = [self._normalizeName(name) for name in citation[field]]
        names = [name for name in names if name]
        for index, name in enumerate(names, start=1):
            self._generateAuthor(
                template, name, para, multiprefix, index if len(names) > 1 else None
            )

    @staticmethod
    def _normalizeName(name):
        if isinstance(name, list):
            first, last = (
                part.strip() if isinstance(part, str) else ""
                for part in (name + ["", ""])[:2]
            )
            return (first, last) if first and last else first or last
        return name.strip() if isinstance(name, str) else ""

    def _fragment_editors(self, template, citation):
        return self._fragment_authors(template, citation, field="editors")

    def _generateAuthor(
        self, template, name, para="author", multiprefix="", index=None
    ):
        istr = str(index) if index else ""

        if isinstance(name, tuple):
            template.add(multiprefix + "first" + istr, name[0])
            template.add(multiprefix + "last" + istr, name[1])
        else:
            template.add(para + istr, name)
