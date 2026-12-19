"""Parse public ad text and pagination from a PenPalsNow search response."""

import re
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser


class ParseError(ValueError):
    """A response cannot be safely treated as the requested results page."""


@dataclass
class Listing:
    country: str
    age_group: str
    gender: str
    last_modified: str
    content: str
    name: str = ""


@dataclass
class Page:
    total: int
    end: int
    listings: list[Listing]
    next_form: dict[str, str] | None


_NUMBER = r"([0-9][0-9,]{0,11})"
_RANGE = re.compile(
    rf"{_NUMBER}\s+PenpalsNow ads? match(?:es)? your requirements\.?\s*"
    rf"Displaying ads?\s+{_NUMBER}\s*[-–]\s*{_NUMBER}", re.I,
)
_EMPTY = re.compile(
    r"\b(?:no|0)\s+(?:matching\s+)?(?:penpalsnow!?\s+)?"
    r"(?:ads?|profiles?|pen\s*pals?|(?:search\s+)?results?|matches)\b", re.I,
)
_ADDRESS = re.compile(
    r"[\w.!#$%&'*+/=?^\x60{|}~-]{1,128}\s*(?:[@＠]|\[\s*at\s*\]|\(\s*at\s*\))\s*"
    r"[\w-]+(?:(?:[.．]|\s+[.．]\s*|\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\))\s*)[\w-]+)+", re.I,
)
_HANDLE = re.compile(r"(?<!\S)[^\s@＠]*[@＠](?:\S*[\w@＠])?")
_LABELS = {"name": "name", "city & country": "country", "age group": "age_group", "gender": "gender"}
ADULT_GROUPS = ("19-22", "23-30", "31-40", "41-50", "50+")
_ACTIONS = {"/do/search.html", "search.html", "./search.html",
            "https://www.penpalsnow.com/do/search.html", "https://penpalsnow.com/do/search.html"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
         "meta", "param", "source", "track", "wbr"}


def _date(text):
    if re.fullmatch(r"[0-9]{8}", text):
        try:
            return datetime.strptime(text, "%Y%m%d").date().isoformat()
        except ValueError:
            pass
    return text


class _SearchParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.bounds = None
        self.empty = False
        self.listings = []
        self.values = {}
        self.label = ""
        self.field = self.tag = self.ignored = ""
        self.depth = self.hidden_depth = 0
        self.parts = []
        self.form = self.next_form = None

    def finish_ad(self):
        if "content" in self.values:
            age = self.values.get("age_group", "")
            self.listings.append(Listing(
                country=self.values.get("country", ""),
                age_group=age,
                gender=self.values.get("gender", ""),
                last_modified=self.values.get("last_modified", ""),
                content=self.values["content"],
                name=self.values.get("name", "") if age in ADULT_GROUPS else "",
            ))
        self.values = {}
        self.label = ""

    def handle_starttag(self, tag, attrs):
        if self.ignored:
            if tag == self.ignored:
                self.hidden_depth += 1
            return
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").lower().split()
        style = re.sub(r"\s+", "", attrs.get("style") or "").lower()
        if (tag in {"script", "style", "template", "noscript"} or "showemail" in classes
                or "hidden" in attrs or attrs.get("aria-hidden") == "true"
                or "display:none" in style or "visibility:hidden" in style):
            if tag not in _VOID:
                self.ignored, self.hidden_depth = tag, 1
            return

        if self.field:
            if tag == self.tag:
                self.depth += 1
            if tag in {"br", "div", "p"}:
                self.parts.append("\n")
            return

        if "footnote" in classes:
            field = "summary"
        elif "ppadkey" in classes:
            field = "label"
        elif "ppadvaluemsg" in classes:
            field = "content"
        elif "ppaddatevalue" in classes:
            field = "last_modified"
        elif self.label and ("ppadvalue" in classes or "ppadvaluebold" in classes):
            field, self.label = self.label, ""
        else:
            if (tag == "form" and (attrs.get("method") or "").lower() == "post"
                    and attrs.get("action") in _ACTIONS):
                self.form = {}
            elif tag == "input" and self.form is not None and "disabled" not in attrs:
                key = (attrs.get("name") or "").lower()
                if key in {"numb", "transfer", "search"}:
                    self.form[key] = attrs.get("value") or ""
            return
        self.field, self.tag, self.depth, self.parts = field, tag, 1, []

    def handle_data(self, data):
        if self.ignored:
            return
        if self.field:
            # Collapse HTML source indentation. Only markup creates line breaks.
            self.parts.append(re.sub(r"\s+", " ", data))
        elif _EMPTY.search(data):
            self.empty = True

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored:
                self.hidden_depth -= 1
                if not self.hidden_depth:
                    self.ignored = ""
            return
        if tag == "form" and self.form is not None:
            if re.match(r"Next\b", self.form.get("search", ""), re.I):
                self.next_form = self.form
            self.form = None
        if tag == "td":
            self.finish_ad()
        if not self.field:
            return
        if tag != self.tag:
            if tag in {"div", "p"}:
                self.parts.append("\n")
            return
        self.depth -= 1
        if self.depth:
            return
        field, self.field = self.field, ""
        text = "\n".join(" ".join(s.split()) for s in "".join(self.parts).splitlines()).strip()
        if field == "summary":
            match = _RANGE.search(" ".join(text.split()))
            if match:
                self.bounds = tuple(int(n.replace(",", "")) for n in match.groups())
            elif _EMPTY.search(text):
                self.empty = True
        elif field == "label":
            label = text.rstrip(": ").casefold()
            if label == "name":
                self.finish_ad()
            self.label = _LABELS.get(label, "")
        elif field == "name":
            # A display name is free text. Don't carry addresses or handles into it.
            if not (_ADDRESS.search(text) or "@" in text or "＠" in text):
                self.values[field] = " ".join(text.split())
        elif field == "country":
            self.values[field] = text.rsplit("\n", 1)[-1]
        elif field == "last_modified":
            self.values[field] = _date(text)
        elif field == "content":
            if "content" in self.values:
                self.finish_ad()
            text = _ADDRESS.sub("[email removed]", text)
            self.values[field] = _HANDLE.sub("[contact removed]", text)
        else:
            self.values[field] = text


def parse_page(html: str, offset: int) -> Page:
    """Check the site's one-based range against the number of ads already read."""
    parser = _SearchParser()
    parser.feed(html)
    parser.close()
    parser.finish_ad()
    if not offset and not parser.listings and (
            (parser.empty and not parser.bounds) or parser.bounds in ((0, 0, 0), (0, 1, 0))):
        return Page(0, 0, [], None)
    if not parser.bounds:
        raise ParseError("Missing search results range. Collection stopped to avoid skipping ads.")
    total, start, end = parser.bounds
    if start != offset + 1 or not 1 <= start <= end <= total:
        raise ParseError(f"Expected ad {offset + 1}, received range {start}–{end} of {total}.")
    if len(parser.listings) != end - offset:
        raise ParseError("The page's message fields do not match its advertised result count.")
    next_form = parser.next_form if end < total else None
    if end < total and (not next_form or next_form.get("numb") != str(end)
                        or not next_form.get("transfer", "").strip()):
        raise ParseError("The page did not provide a valid Next form for the following ads.")
    return Page(total, end, parser.listings, next_form)
