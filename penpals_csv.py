"""Export public listings, optionally matching a user-supplied contact CSV."""

import csv
import io
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TextIO

from penpals_parser import ADULT_GROUPS


HEADERS = ("Email address", "Name", "Country", "Age", "Gender", "Message")
_LISTING_COLUMNS = {"country": {"country"}, "age_group": {"age", "agegroup"}, "gender": {"gender", "sex"}}
_ATOM = r"[a-z0-9!#$%&'*+/=?^_\x60{|}~-]+"
_ADDRESS = re.compile(
    rf"{_ATOM}(?:\.{_ATOM})*@"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",
    re.ASCII | re.IGNORECASE,
)
_RESERVED = re.compile(r"(?:^|\.)(?:invalid|test|localhost|example|example\.(?:com|net|org))$")
_FORMULA = re.compile(r"^[\t\r\n]|^\s*[=+\-@＝＋－＠]")


@dataclass(frozen=True)
class Contact:
    email: str
    name: str = ""
    country: str | None = None
    age_group: str | None = None
    gender: str | None = None


NO_CONTACT = Contact("")


def message_key(text: str) -> str:
    """Keep capitalization and punctuation significant."""
    return " ".join(text.split())


def _valid_address(value: str) -> bool:
    if len(value) > 254 or not _ADDRESS.fullmatch(value):
        return False
    local, domain = value.split("@")
    return len(local) <= 64 and not _RESERVED.search(domain.lower())


def _column(header: list[str], aliases: set[str], *, optional=False) -> int | None:
    positions = [i for i, name in enumerate(header) if name in aliases]
    if optional:
        if not positions:
            return None
        if len(positions) > 1:
            raise ValueError(f"Use only one column for {' or '.join(sorted(aliases))}.")
    if len(positions) != 1:
        raise ValueError("Use one Email address or Email column and one Message or Content column.")
    return positions[0]


def parse_contacts(raw: bytes) -> dict[str, Contact]:
    """Map complete messages to unambiguous contacts from the user's CSV."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Save the contact CSV as UTF-8 and try again.") from None
    if "\x00" in text:
        raise ValueError("Choose a UTF-8 CSV file with no null characters.")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    matches = {}
    conflicts = set()
    conflicting_names = set()
    try:
        header = next((row for row in reader if row), [])
        names = [re.sub(r"[\s_-]+", "", name.casefold()) for name in header]
        email = _column(names, {"email", "emailaddress"})
        message = _column(names, {"message", "content"})
        name_col = _column(names, {"name", "displayname"}, optional=True)
        metadata = {}
        for field, aliases in _LISTING_COLUMNS.items():
            column = _column(names, aliases, optional=True)
            if column is not None:
                metadata[field] = column
        for row in reader:
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            if len(row) != len(header):
                raise ValueError(
                    f"Check line {reader.line_num} of the contact CSV. "
                    f"Expected {len(header)} columns and found {len(row)}."
                )
            # Undo only the spreadsheet prefix added by the six-column exporter.
            if name_col is not None and len(metadata) == len(_LISTING_COLUMNS):
                row = [s[1:] if s.startswith("'") and _FORMULA.match(s[1:]) else s for s in row]
            info = {field: message_key(row[i]).casefold() for field, i in metadata.items()}
            if "age_group" in info and info["age_group"] not in ADULT_GROUPS:
                continue
            address = row[email].strip()
            key = message_key(row[message])
            if not key or key in conflicts or not _valid_address(address):
                continue
            name = row[name_col].strip() if name_col is not None else ""
            previous = matches.get(key)
            if previous is None:
                matches[key] = Contact(address, name, **info)
                continue
            different_name = (name and previous.name
                              and message_key(previous.name).casefold() != message_key(name).casefold())
            if (previous.email.casefold() != address.casefold()
                    or any(getattr(previous, k) != v for k, v in info.items())
                    or (metadata and different_name)):
                conflicts.add(key)
                del matches[key]
            elif name and key not in conflicting_names:
                if different_name:
                    conflicting_names.add(key)
                    matches[key] = replace(previous, name="")
                elif not previous.name:
                    matches[key] = replace(previous, name=name)
    except csv.Error:
        raise ValueError(f"Check the CSV formatting near line {reader.line_num}.") from None
    return matches


def match_contact(text: str, contacts: Mapping[str, Contact], counts: Counter,
                  row: Mapping[str, str] | None = None) -> Contact:
    """Require a unique full message and verify all supplied listing metadata."""
    if not contacts or (row is not None and row.get("age_group") not in ADULT_GROUPS):
        return NO_CONTACT
    key = message_key(text)
    if not key or counts[key] != 1:
        return NO_CONTACT
    # A spreadsheet-safe CSV can encode "+Hi" and "'+Hi" identically.
    if _FORMULA.match(key) and counts.get("'" + key):
        return NO_CONTACT
    contact = contacts.get(key)
    if not contact:
        return NO_CONTACT
    has_metadata = False
    for field in _LISTING_COLUMNS:
        expected = getattr(contact, field)
        if expected is not None:
            has_metadata = True
            if row is None or expected.casefold() != message_key(row.get(field, "")).casefold():
                return NO_CONTACT
    if (has_metadata and contact.name and row.get("name")
            and message_key(contact.name).casefold() != message_key(row["name"]).casefold()):
        return NO_CONTACT
    return contact


def display_name(row: Mapping[str, str], contact: Contact) -> str:
    """Older saved listings lack a name. Keep their optional contact fallback."""
    return row.get("name") or contact.name


def _cell(value: str) -> str:
    return "'" + value if _FORMULA.match(value) else value


def write_csv(stream: TextIO, rows: Iterable[Mapping[str, str]], contacts: Mapping[str, Contact],
              message_only: bool = False) -> int:
    """Write a text CSV and return how many rows received a contact address."""
    writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
    if message_only:
        writer.writerow(["Message"])
        writer.writerows([_cell(row["content"])] for row in rows if row["content"].strip())
        return 0

    # Different listings can repeat the same text. Never attach an address to
    # either listing when the text cannot uniquely identify one of them.
    counts = Counter()
    if contacts:
        if not isinstance(rows, Sequence):
            rows = list(rows)
        counts.update(message_key(row["content"]) for row in rows)
    writer.writerow(HEADERS)
    matched = 0
    for row in rows:
        contact = match_contact(row["content"], contacts, counts, row)
        if contact.email and _valid_address(contact.email):
            matched += 1
        else:
            contact = NO_CONTACT
        fields = (contact.email, display_name(row, contact), row["country"],
                  row["age_group"], row["gender"], row["content"])
        writer.writerow(map(_cell, fields))
    return matched
