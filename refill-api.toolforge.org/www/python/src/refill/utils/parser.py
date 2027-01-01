import dateparser
import mwparserfromhell
from mwparserfromhell.nodes.external_link import ExternalLink
from mwparserfromhell.nodes.template import Template
from mwparserfromhell.nodes.text import Text
from mwparserfromhell.wikicode import Wikicode

from ..models import Citation
from . import Utils


class Parser:
    TEMPLATE_TYPE_MAPPING = {
        "Cite web": "webpage",
        "Cite journal": "journalArticle",
        "Cite news": "magazineArticle",
        "Cite book": "manuscript",
    }
    TEMPLATE_FIELD_MAPPING = {
        "title": "title",
        "url": "url",
        "doi": "doi",
        "pmid": "pmid",
        "pmc": "pmc",
    }

    def parse(content: Wikicode):
        if type(content) is str:
            content = mwparserfromhell.parse(content)

        citation = Citation()
        found_source = False
        found_archive = False
        archive_title = ""
        for node in content.ifilter(recursive=False):
            if type(node) is ExternalLink:
                if found_source:
                    return False
                found_source = True
                citation.url = str(node.url)
                if node.title:
                    citation.title = str(node.title)
            elif type(node) is Template:
                tname = Utils.homogenizeTemplateName(str(node.name))
                if tname in Parser.TEMPLATE_TYPE_MAPPING:
                    if found_source:
                        return False
                    found_source = True
                    citation.type = Parser.TEMPLATE_TYPE_MAPPING[tname]

                    names = [str(param.name).strip() for param in node.params]
                    if len(names) != len(set(names)):
                        return False
                    status_names = {"url-status", "deadurl", "dead-url"}
                    if sum(name in status_names for name in names) > 1:
                        return False
                    for param, pname in zip(node.params, names):
                        if pname in status_names:
                            value = str(param.value).strip().lower()
                            if pname == "url-status":
                                valid = {"live": False, "dead": True}
                            else:
                                valid = {
                                    "yes": True,
                                    "y": True,
                                    "no": False,
                                    "n": False,
                                }
                            if value not in valid:
                                return False
                            citation.deadurl = valid[value]
                        elif pname in Parser.TEMPLATE_FIELD_MAPPING:
                            citation[Parser.TEMPLATE_FIELD_MAPPING[pname]] = str(
                                param.value
                            )
                        else:
                            # Do not touch citations with unparsable data
                            return False
                elif tname == "Webarchive":
                    names = [str(param.name).strip() for param in node.params]
                    if (
                        found_archive
                        or len(names) != len(set(names))
                        or set(names) - {"url", "date", "title"}
                    ):
                        return False
                    found_archive = True
                    if node.has("url"):
                        citation.archiveurl = str(node.get("url").value)
                    if citation.archiveurl and node.has("date"):
                        parsed_date = dateparser.parse(
                            str(node.get("date").value).strip(),
                            settings={
                                "STRICT_PARSING": True,
                                "PARSERS": ["absolute-time"],
                            },
                        )
                        if parsed_date is not None:
                            citation.archivedate = parsed_date.date()
                    if node.has("title"):
                        archive_title = str(node.get("title").value)
                else:
                    return False
            elif type(node) is Text:
                if str(node).strip():
                    # Non-empty text node
                    return False
            else:
                # Do not touch citations with unparsable data
                return False

        if archive_title and not citation.title:
            citation.title = archive_title
        if citation.isOriginal("deadurl") and not citation.archiveurl:
            # The formatter only emits status for archived citations.
            return False
        if citation.isLocatable():
            return citation
        return False
