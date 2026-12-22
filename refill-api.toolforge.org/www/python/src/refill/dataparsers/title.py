from ..models import Citation

CHALLENGE_TITLES = {
    "attention required! | cloudflare",
    "shieldsquare captcha",
    "verify you are human",
    "403 forbidden",
    "404 not found",
    "503 service unavailable",
}


def is_source_title(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value.strip().casefold() not in CHALLENGE_TITLES
    )


class Title:
    def apply(self, citation: Citation) -> Citation:
        if citation.isOriginal("title") or "soup" not in citation.raw:
            return citation

        node = citation.raw["soup"].title
        if node:
            title = node.get_text(" ", strip=True)
            if is_source_title(title):
                citation.title = title
                citation.raw["html_title"] = citation.title

        return citation
