import re

from ..models import Citation
from .title import is_source_title


class RIS:
    MAPPING = {
        "UR": "url",
        "TI": "title",
        "T1": "title",
        "T2": "journal",
        "DO": "doi",
        "VL": "volume",
        "IS": "issue",
        "DB": "via",
    }

    @staticmethod
    def _author_key(name):
        if isinstance(name, list):
            return " ".join(part.strip() for part in name if part.strip()).casefold()
        family, comma, given = name.partition(",")
        canonical = f"{given.strip()} {family.strip()}" if comma else name
        return " ".join(canonical.casefold().split())

    def apply(self, citation: Citation) -> Citation:
        if "ris" not in citation.raw:
            return citation

        names = {"AU": "authors", "ED": "editors"}
        seen = {
            tag: {self._author_key(name) for name in citation[field]}
            for tag, field in names.items()
        }
        bounds = {"SP": "", "EP": ""}
        first_record = re.split(
            r"(?m)^[ \t]*ER[ \t]+-", citation.raw["ris"], maxsplit=1
        )[0]
        is_chapter_record = bool(
            re.search(r"(?m)^[ \t]*TY[ \t]+-[ \t]*CHAP[ \t]*\r?$", first_record)
        )
        for line in citation.raw["ris"].splitlines():
            match = re.match(r"^\s*([A-Z][A-Z0-9])\s+-\s*(.*)$", line)
            if not match:
                continue
            tag, value = match[1], match[2].strip()
            if tag == "ER":
                break
            if not value:
                continue
            if tag in names:
                field = names[tag]
                key = self._author_key(value)
                if key not in seen[tag] and not citation.isOriginal(field):
                    citation[field].append(value)
                    seen[tag].add(key)
            elif tag in bounds:
                bounds[tag] = value
            elif tag == "PY":
                year = re.match(r"^([0-9]{4})(?=$|[/-])", value)
                if year and not citation.isOriginal("year"):
                    citation.year = int(year[1])
            elif tag in self.MAPPING:
                field = self.MAPPING[tag]
                # An untyped RIS title may describe the chapter, even if
                # Citoid supplied only the containing book's title.
                if (
                    tag in {"TI", "T1"}
                    and citation.type in {"book", "manuscript"}
                    and citation.title
                    and citation.title != citation.raw.get("html_title")
                    and not is_chapter_record
                ):
                    continue
                if citation.type == "bookSection" or (
                    citation.type in {"book", "manuscript"}
                    and (citation.chapter or is_chapter_record)
                ):
                    if tag in {"TI", "T1"}:
                        # A lone RIS title is ambiguous unless the record explicitly
                        # identifies itself as a chapter.
                        if not is_chapter_record:
                            continue
                        field = "chapter"
                        if citation.chapter or not is_source_title(value):
                            continue
                    elif tag == "T2":
                        # An HTML page title may describe the chapter. A CHAP
                        # container takes priority over that fallback only.
                        if not is_source_title(value):
                            continue
                        if citation.title and not (
                            is_chapter_record
                            and citation.title == citation.raw.get("html_title")
                        ):
                            continue
                        field = "title"
                if not citation.isOriginal(field):
                    citation[field] = value
                    if field == "title":
                        citation.raw.pop("html_title", None)

        if not citation.isOriginal("pages"):
            start, end = bounds["SP"], bounds["EP"]
            if start and end and start != end:
                citation.pages = f"{start}-{end}"
            elif start or end:
                citation.pages = start or end
        return citation
