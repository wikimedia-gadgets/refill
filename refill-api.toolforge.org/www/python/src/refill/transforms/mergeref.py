import re
from collections import defaultdict
from unicodedata import normalize

from ..utils import Utils
from .transform import Transform

REVIEW_MARKER = re.compile(r"RFL[ce]\d+LFR")
TEMPLATE_REF_PARAM = re.compile(r"(?:[1-9]|(?:name|n)[1-9]?)")


class MergeRef(Transform):
    def __init__(self, ctx=None):
        super().__init__(ctx)

    @staticmethod
    def _find_attribute(tag, attribute):
        return next(
            (
                item
                for item in reversed(tag.attributes)
                if str(item.name).strip().lower() == attribute
            ),
            None,
        )

    @classmethod
    def _attribute(cls, tag, attribute):
        item = cls._find_attribute(tag, attribute)
        if item is None:
            return ""
        # Cite uses NFC and preserves case in reference and group names.
        return normalize("NFC", str(item.value or "").strip())

    @classmethod
    def _set_name(cls, tag, name):
        item = cls._find_attribute(tag, "name")
        if item is not None:
            item.value = name
        else:
            tag.add("name", name)

    @staticmethod
    def _generate_name(existing):
        name = "auto"
        suffix = 0
        while name in existing:
            suffix += 1
            name = f"auto{suffix}"
        return name

    def apply(self, wikicode):
        self._ctx.reportProgress("SCANNING", 0, {})
        groups = defaultdict(list)
        for tag in wikicode.ifilter_tags():
            if str(tag.tag).lower() == "ref":
                identity = [
                    str(attr.name).strip().lower()
                    for attr in tag.attributes
                    if str(attr.name).strip().lower()
                    in {"name", "group", "follow", "extends"}
                ]
                if len(identity) != len(set(identity)):
                    # An ambiguous group/name can refer to any candidate definition.
                    # Do not rewrite the page's reference identities in this case.
                    self._ctx.reportProgress("SUCCESS", 1, {})
                    return wikicode
                groups[self._attribute(tag, "group")].append(tag)

        template_uses = defaultdict(set)
        for template in wikicode.ifilter_templates():
            if not template.name.matches(("R", "Template:R")):
                continue
            # Group aliases are equivalent. If several are present, reserve
            # the names in every candidate group rather than guessing priority.
            ref_groups = {
                normalize("NFC", str(template.get(key).value).strip())
                for key in ("group", "grp", "g")
                if template.has(key)
            } or {""}
            names = {
                normalize("NFC", str(param.value).strip())
                for param in template.params
                if TEMPLATE_REF_PARAM.fullmatch(str(param.name).strip())
            } - {""}
            for group in ref_groups:
                template_uses[group].update(names)

        self._ctx.reportProgress("MERGING", 0, {})
        for group, tags in groups.items():
            self._merge_group(wikicode, tags, template_uses[group])
        self._ctx.reportProgress("SUCCESS", 1, {})
        return wikicode

    def _merge_group(self, wikicode, tags, template_uses):
        definitions = defaultdict(list)
        uses = defaultdict(list)
        reserved = set(template_uses)
        special = set(template_uses)
        for tag in tags:
            name = self._attribute(tag, "name")
            if name:
                reserved.add(name)
            unsupported = [
                str(attr.name).strip().lower()
                for attr in tag.attributes
                if str(attr.name).strip().lower() not in {"name", "group"}
            ]
            if unsupported:
                if name:
                    special.add(name)
                for attr in ("follow", "extends"):
                    target = self._attribute(tag, attr)
                    if target:
                        special.add(target)
                        reserved.add(target)
                continue
            contents = Utils.unmarkWikicode(str(tag.contents))
            if not tag.self_closing and contents:
                definitions[name].append((contents, tag))
            elif name:
                uses[name].append(tag)

        same_content = defaultdict(list)
        for name, entries in definitions.items():
            if name in special:
                continue
            existing_contents = {contents for contents, _ in entries}
            if name and len(existing_contents) > 1:
                # A named reuse is ambiguous when definitions disagree. Preserve
                # the entire name in that case instead of retargeting reuses.
                if uses[name]:
                    continue
                chosen = min(
                    existing_contents, key=lambda contents: (len(contents), contents)
                )
                for contents, tag in entries:
                    if contents != chosen:
                        tag.attributes[:] = [
                            item
                            for item in tag.attributes
                            if str(item.name).strip().lower() != "name"
                        ]
                    same_content[contents].append(tag)
            else:
                for contents, tag in entries:
                    same_content[contents].append(tag)

        positions = {id(tag): index for index, tag in enumerate(tags)}
        for duplicate_tags in same_content.values():
            if len(duplicate_tags) < 2:
                continue
            duplicate_tags.sort(key=lambda tag: positions[id(tag)])
            aliases = {self._attribute(tag, "name") for tag in duplicate_tags} - {""}
            name = (
                min(aliases, key=lambda alias: (len(alias), alias))
                if aliases
                else self._generate_name(reserved)
            )
            reserved.add(name)
            for index, tag in enumerate(duplicate_tags):
                self._set_name(tag, name)
                if index:
                    # Keep review buttons next to the original ref location.
                    markers = REVIEW_MARKER.findall(str(tag.contents))
                    if markers:
                        wikicode.insert_before(tag, "".join(markers))
                    tag.self_closing = True
            for alias in aliases - {name}:
                for tag in uses[alias]:
                    self._set_name(tag, name)
