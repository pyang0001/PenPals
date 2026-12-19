"""Offline coverage of the optional contact join and spreadsheet-safe CSVs."""

import csv
import io
import unittest
from collections import Counter

from penpals_csv import Contact, HEADERS, match_contact, message_key, parse_contacts, write_csv
from penpals_parser import ADULT_GROUPS


EMAIL = "qa+pen@sampleletters.co"
AD = dict(country="United States", age_group="31-40", gender="male", content='Hello, "there".\nCafé!')


class ExportTests(unittest.TestCase):
    def output(self, rows, contacts, **kwargs):
        stream = io.StringIO(newline="")
        count = write_csv(stream, iter(rows), contacts, **kwargs)
        stream.seek(0)
        return count, list(csv.reader(stream))

    def test_matching_across_headers_and_line_endings(self):
        for label in ("Email", "E-Mail Address", "Email address"):
            raw = f'\ufeffNote, Content ,{label}\r\nx,"Hello, ""there"".\r\n Café!",{EMAIL}\r\n'
            contacts = parse_contacts(raw.encode())
            count, data = self.output([AD], contacts)
            self.assertEqual(count, 1)
            self.assertEqual(data[0], ["Email address", "Name", "Country", "Age", "Gender", "Message"])
            self.assertEqual(data[1], [EMAIL, "", "United States", "31-40", "male", AD["content"]])

    def test_optional_name_column_and_display_name_alias(self):
        for label in ("Name", "Display name"):
            with self.subTest(label=label):
                raw = f'{label},Email,Message\r\n"River, Zoë",{EMAIL},Greetings\r\n'
                contacts = parse_contacts(raw.encode())
                self.assertEqual(contacts, {"Greetings": Contact(EMAIL, "River, Zoë")})
                count, data = self.output([dict(AD, content="Greetings")], contacts)
                self.assertEqual(count, 1)
                self.assertEqual(data[1][:2], [EMAIL, "River, Zoë"])

    def test_legacy_message_match_requires_adult_age_when_given_a_listing(self):
        contacts = parse_contacts(f"Email,Message\n{EMAIL},Hello".encode())
        counts = Counter({"Hello": 1})
        self.assertEqual(match_contact("Hello", contacts, counts), Contact(EMAIL))
        for age in ("16-18", "", "unknown", "18", *ADULT_GROUPS):
            with self.subTest(age=age):
                row = dict(AD, content="Hello", age_group=age)
                expected = EMAIL if age in ADULT_GROUPS else ""
                self.assertEqual(match_contact("Hello", contacts, counts, row).email, expected)
                count, result = self.output([row], contacts)
                self.assertEqual((count, result[1][0]), (int(bool(expected)), expected))

    def test_contact_age_headers_and_mixed_input(self):
        for header in ("Age", "Age group", "AGE_GROUP", "age-group"):
            with self.subTest(header=header):
                raw = f"Email,Message,{header}\n"
                for index, age in enumerate((*ADULT_GROUPS, "16-18", "", "unspecified", "17")):
                    raw += f"{EMAIL},message {index},{age}\n"
                contacts = parse_contacts(raw.encode())
                self.assertEqual(set(contacts), {f"message {i}" for i in range(len(ADULT_GROUPS))})

    def test_six_column_import_checks_all_supplied_fields(self):
        raw = ",".join(HEADERS) + f"\r\n{EMAIL},Casey K.,United States,31-40,Male,Hello\r\n"
        contacts = parse_contacts(raw.encode())
        counts = Counter({"Hello": 1})
        self.assertFalse(match_contact("Hello", contacts, counts).email)
        listing = dict(AD, content="Hello", name="casey   k.")
        for field, bad in (("age_group", "41-50"), ("age_group", "16-18"),
                           ("gender", "female"), ("country", "Canada"),
                           ("country", ""), ("name", "Jules")):
            with self.subTest(field=field):
                row = dict(listing, **{field: bad})
                self.assertFalse(match_contact("Hello", contacts, counts, row).email)
                count, result = self.output([row], contacts)
                self.assertEqual((count, result[1][0]), (0, ""))
        for name in ("", "Casey K.", "casey   k."):
            row = dict(listing, name=name)
            self.assertEqual(match_contact("Hello", contacts, counts, row).email, EMAIL)
            self.assertEqual(self.output([row], contacts)[0], 1)
        self.assertEqual(self.output([listing, dict(listing, name="Other")], contacts)[0], 0)

    def test_conflicting_listing_metadata_cannot_weaken_matching(self):
        first = f"{EMAIL},Lee,United States,31-40,male,Hello\n"
        for conflicting in (first.replace("Lee", "Pat"), first.replace("male", "female"),
                            first.replace("United States", "Canada"), first.replace("31-40", "50+")):
            raw = ",".join(HEADERS) + "\n" + first + conflicting + first
            self.assertEqual(parse_contacts(raw.encode()), {})

    def test_six_column_csv_roundtrip_with_spreadsheet_escaping(self):
        row = dict(AD, name="-River", content="+Hello,\nworld!")
        buffer = io.StringIO(newline="")
        write_csv(buffer, [row], {message_key(row["content"]): Contact(EMAIL)})
        contacts = parse_contacts(buffer.getvalue().encode("utf-8-sig"))
        count, result = self.output([row], contacts)
        self.assertEqual(count, 1)
        self.assertEqual(result[1], [EMAIL, "'-River", "United States", "31-40", "male", "'+Hello,\nworld!"])
        ambiguous = dict(row, content="'" + row["content"])
        self.assertEqual(self.output([row, ambiguous], contacts)[0], 0)

    def test_conflicting_names_keep_only_shared_address(self):
        raw = f"Email,Message,Name\n{EMAIL},same,Ada\n{EMAIL},same,Lee\n{EMAIL},same,Ada\n"
        contacts = parse_contacts(raw.encode())
        self.assertEqual(contacts, {"same": Contact(EMAIL)})
        count, data = self.output([dict(AD, content="same")], contacts)
        self.assertEqual(count, 1)
        self.assertEqual(data[1][:2], [EMAIL, ""])

    def test_duplicate_contact_with_only_one_name_keeps_that_name(self):
        for first, second in (("Lee", ""), ("", "Lee")):
            raw = f"Email,Message,Name\n{EMAIL},same,{first}\n{EMAIL},same,{second}\n"
            self.assertEqual(parse_contacts(raw.encode()), {"same": Contact(EMAIL, "Lee")})

    def test_conflicting_and_invalid_addresses_never_match(self):
        raw = f"Email,Message\n{EMAIL},same\nother@sampleletters.co,same\n{EMAIL},same\n"
        for bad in ("", "hidden", "bad@address", "bad@-test.co", "test@EXAMPLE.COM",
                    "qa@example.invalid", "a@sub.example.net", "bad..name@sampleletters.co"):
            raw += f"{bad},example\n"
        self.assertEqual(parse_contacts(raw.encode()), {})

    def test_repeated_or_inexact_listing_text_is_not_matched(self):
        rows = [AD, dict(AD, content=AD["content"].replace("\n", "  ")),
                dict(AD, content=AD["content"].lower()), dict(AD, content="Café!")]
        count, data = self.output(rows, {message_key(AD["content"]): Contact(EMAIL, "Lee")})
        self.assertEqual(count, 0)
        self.assertEqual([row[:2] for row in data[1:]], [["", ""]] * len(rows))

    def test_preserve_rows_without_inferring_emails(self):
        count, data = self.output([dict(AD, content=EMAIL), AD], {})
        self.assertEqual(count, 0)
        self.assertEqual(len(data), 3)
        self.assertEqual(data[1][:2], ["", ""])
        self.assertEqual(data[2][-1], AD["content"])

    def test_message_only_and_formula_protection(self):
        rows = [dict(AD, country="+1", content="  =1+2"), AD]
        contacts = {message_key(AD["content"]): Contact(EMAIL, "=1+2")}
        count, data = self.output(rows, contacts, message_only=True)
        self.assertEqual((count, data), (0, [["Message"], ["'  =1+2"], [AD["content"]]]))
        _, full = self.output(rows, contacts)
        self.assertEqual(full[1][2], "'+1")
        self.assertEqual(full[2][:2], [EMAIL, "'=1+2"])

    def test_malformed_files(self):
        for raw in (b"", b"Name,Email", b"Email,Email Address,Message", b"\xff",
                    b"Email,Name,Display Name,Message",
                    b"Email,Message,Age,Age group", b"Email,Message,Country,country",
                    b"Email,Message,Gender,GENDER",
                    b"Email,Message\nmissing", b'Email,Message\nx,"unfinished'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_contacts(raw)
