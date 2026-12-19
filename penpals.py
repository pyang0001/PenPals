"""PenPalsNow public search client and resumable local collection."""

import io
import json
import sqlite3
import sys
import threading
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from penpals_csv import display_name, match_contact, message_key, parse_contacts, write_csv
from penpals_parser import ADULT_GROUPS, ParseError, parse_page


# A one-file build unpacks its resources to a temporary directory. Only the
# executable's own directory persists across launches of the portable app.
BUNDLE_ROOT = Path(__file__).resolve().parent
ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else BUNDLE_ROOT
COUNTRIES = {
    "US": "United States", "ALL": "All countries", "AU": "Australia",
    "CA": "Canada", "FR": "France", "DE": "Germany", "IN": "India",
    "JP": "Japan", "GB": "United Kingdom",
}
AGES = ("", "16-18", *ADULT_GROUPS)
GENDERS = ("", "male", "female")
PAGE_SIZE = 25


@dataclass(frozen=True)
class Search:
    country: str = "US"
    age: str = ""
    gender: str = ""
    pages: int = 0

    def __post_init__(self):
        if self.country not in tuple(COUNTRIES) or self.age not in AGES or self.gender not in GENDERS:
            raise ValueError("Choose a valid country, age group and gender.")
        if type(self.pages) is not int or not 0 <= self.pages <= 10000:
            raise ValueError("Enter a whole number of pages, or 0 for all pages.")

    def first_form(self):
        return {"country": "" if self.country == "ALL" else self.country,
                "agegroup": self.age, "sex": self.gender, "flag_search": "1",
                "search": "Find penpals!", "numb": "0"}


def fetch_public(form):
    """Use only the public search form. Never follow links in an ad."""
    conn = HTTPSConnection("www.penpalsnow.com", timeout=25)
    try:
        conn.request("POST", "/do/search.html", urlencode(form), {
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "PenPals-PublicReader/1.0", "Accept": "text/html", "Connection": "close",
        })
        with conn.getresponse() as response:
            if response.status == 429:
                raise ValueError("The site requested a break. Please wait before resuming.")
            if response.status in {502, 503, 504}:
                raise ConnectionError("Search temporarily unavailable.")
            if response.status != 200 or response.headers.get_content_type() != "text/html":
                raise ValueError(f"Expected search results. The site returned HTTP {response.status}.")
            limit = 4 * 1024 * 1024
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise ValueError("The response was larger than a normal search page.")
            encoding = response.headers.get_content_charset() or "utf-8"
            return raw.decode(encoding, errors="replace")
    finally:
        conn.close()


class Collector:
    """Persist the current run and its cursor in one transaction per page."""

    def __init__(self, root=ROOT, fetch=fetch_public, delay=2):
        self.root = Path(root)
        self.fetch, self.delay = fetch, delay
        self.lock = threading.RLock()
        self.pause = threading.Event()
        self.worker = None
        self.contacts = {}
        self.db_path = self.root / "data" / "collection.sqlite3"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.db_path, check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS progress (id INTEGER PRIMARY KEY, detail TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS listings (position INTEGER PRIMARY KEY, fields TEXT NOT NULL);
        """)
        stored = self.db.execute("SELECT detail FROM progress WHERE id=1").fetchone()
        self.run = json.loads(stored[0]) if stored else None
        if self.run and self.run["state"] in ("running", "pausing"):
            self.run["state"] = "paused"
        self.rows = [json.loads(row[0]) for row in self.db.execute("SELECT fields FROM listings ORDER BY position")]
        self.frequencies = Counter(message_key(row["content"]) for row in self.rows)

    def _save(self, run, rows=(), reset=False):
        with self.db:
            if reset:
                self.db.execute("DELETE FROM listings")
            self.db.executemany("INSERT INTO listings(fields) VALUES (?)",
                                [(json.dumps(row, ensure_ascii=False),) for row in rows])
            self.db.execute("INSERT OR REPLACE INTO progress VALUES (1, ?)", (json.dumps(run),))
        if reset:
            self.rows.clear()
            self.frequencies.clear()
        self.rows.extend(rows)
        self.frequencies.update(message_key(row["content"]) for row in rows)
        self.run = run

    def _contact(self, row):
        return match_contact(row["content"], self.contacts, self.frequencies, row)

    def _matches(self, row, term):
        if term in row["content"].casefold() or term in row["country"].casefold():
            return True
        contact = self._contact(row)
        return term in contact.email.casefold() or term in display_name(row, contact).casefold()

    def view(self, page=1, query=""):
        with self.lock:
            selected = self.rows
            term = query.casefold().strip()
            if term:
                selected = [r for r in self.rows if self._matches(r, term)]
            page = max(1, min(page, (len(selected) + PAGE_SIZE - 1) // PAGE_SIZE))
            offset = (page - 1) * PAGE_SIZE
            result = []
            for row in selected[offset:offset + PAGE_SIZE]:
                contact = self._contact(row)
                result.append(dict(row, email=contact.email, name=display_name(row, contact),
                                   name_checked="name" in row))
            run = {k: v for k, v in self.run.items() if k != "form"} if self.run else None
            return dict(run=run, count=len(self.rows), contacts=len(self.contacts),
                        matches=sum(bool(self._contact(r).email) for r in self.rows) if self.contacts else 0,
                        page=page, pageSize=PAGE_SIZE, found=len(selected), rows=result)

    def contacts_from(self, raw):
        # Keep the user's own contact file out of the public search and database.
        contacts = parse_contacts(raw) if raw is not None else {}
        if raw is not None and not contacts:
            raise ValueError("No unambiguous email and message pairs were found in this file.")
        with self.lock:
            self.contacts = contacts

    def export(self, message_only=False):
        with self.lock:
            if not self.rows:
                raise ValueError("There are no messages to export yet.")
            stream = io.StringIO(newline="")
            write_csv(stream, self.rows, self.contacts, message_only=message_only)
            suffix = "-messages" if message_only else ""
            return self.run["name"] + suffix + ".csv", stream.getvalue().encode("utf-8-sig")

    def _archive(self):
        if not self.rows:
            return
        filename, raw = self.export()
        if self.run["form"] is not None:
            filename = f'{self.run["name"]}-partial-{self.run["scanned"]}.csv'
        folder = self.root / "exports"
        folder.mkdir(exist_ok=True)
        dest = folder / filename
        # Keep earlier exports intact when starting a different search.
        if dest.exists():
            return
        temp = dest.with_suffix(".tmp")
        temp.write_bytes(raw)
        temp.replace(dest)

    def start(self, settings=None):
        """Use settings for a new search, or no settings to resume a saved one."""
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise ValueError("A search is already running.")
            if settings is not None:
                self._archive()
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                name = f"penpals-{settings.country}-{stamp}-{uuid4().hex[:6]}"
                self._save(dict(name=name, settings=asdict(settings), state="running",
                                pages=0, scanned=0, total=None, error="", form=settings.first_form()),
                           reset=True)
            else:
                if not self.run or self.run["state"] not in ("paused", "error"):
                    raise ValueError("There is no unfinished search to resume.")
                self._save(dict(self.run, state="running", error=""))
            self.pause.clear()
            self.worker = threading.Thread(target=self._collect, name="public-search", daemon=True)
            self.worker.start()

    def stop(self):
        with self.lock:
            if self.run and self.run["state"] == "running":
                self.pause.set()
                self.run["state"] = "pausing"

    def wait(self, timeout=None):
        if self.worker:
            self.worker.join(timeout)

    def close(self):
        self.stop()
        self.wait()
        self.db.close()

    def _read_page(self):
        for attempt in range(3):
            try:
                html = self.fetch(self.run["form"])
                return parse_page(html, self.run["scanned"])
            except (HTTPException, OSError):
                if attempt == 2:
                    raise ValueError("Couldn’t reach PenPalsNow. Check the connection and resume.") from None
                if self.pause.wait(5 * (attempt + 1)):
                    return None

    def _collect(self):
        try:
            # A failed export needs only a disk retry, even if a paused search
            # still has a next page. Older final exports have no saved cursor.
            archive_only = self.run["form"] is None or self.run.get("archive_pending")
            while not archive_only and not self.pause.is_set():
                page = self._read_page()
                if page is None:
                    break
                items = [asdict(ad) for ad in page.listings]
                with self.lock:
                    pages = self.run["pages"] + 1
                    limit = self.run["settings"]["pages"]
                    finished = not page.next_form or (limit and pages >= limit)
                    run = dict(self.run, pages=pages, scanned=page.end, total=page.total,
                               form=None if finished else page.next_form)
                    self._save(run, items)
                    if finished:
                        break
                if self.pause.wait(self.delay):
                    break
            with self.lock:
                # On failure the exception handler persists this flag with the error.
                self.run["archive_pending"] = True
                self._archive()
                self.run.pop("archive_pending")
                state = "complete" if self.run["form"] is None else "paused"
                self._save(dict(self.run, state=state))
        except Exception as exc:
            if isinstance(exc, (ParseError, ValueError)):
                error = str(exc)
            elif isinstance(exc, (OSError, sqlite3.Error)):
                error = "Couldn’t save locally. Check disk space and folder permissions."
            else:
                error = f"Search stopped ({type(exc).__name__}). Saved pages are still available."
            with self.lock:
                self.run.update(state="error", error=error)
                try:
                    self._save(self.run)
                except sqlite3.Error:
                    pass
