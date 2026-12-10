import re

from ..models import Citation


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
                if (
                    field == "title"
                    and (citation.type == "bookSection" or citation.chapter)
                    and citation.title
                ):
                    continue
                if not citation.isOriginal(field):
                    citation[field] = value

        if not citation.isOriginal("pages"):
            start, end = bounds["SP"], bounds["EP"]
            if start and end and start != end:
                citation.pages = f"{start}-{end}"
            elif start or end:
                citation.pages = start or end
        return citation
