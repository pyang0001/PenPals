"""Offline smoke test for the portable Windows executable. Run with its path as the argument."""

import argparse
import csv
import io
import json
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from pathlib import Path


VERSION = "PenPals 1.0.0-demo.1"
UI = Path(__file__).resolve().parents[1] / "ui"
HEADERS = ["Email address", "Name", "Country", "Age", "Gender", "Message"]
LISTING = dict(name="Demo Zoë", country="United States", age_group="31-40", gender="female",
               content='A test, with "quotes".\nSecond line.', last_modified="2026-01-01")


def check(condition, message):
    if not condition:
        raise AssertionError(message)


@contextmanager
def serve(exe, cwd):
    """Wait for the assigned port. Closing this test's input pipe stops the server."""
    log = cwd.parent / "server.log"
    with log.open("wb") as output:
        process = subprocess.Popen(
            [exe, "--no-browser", "--port", "0", "--stop-on-eof"], cwd=cwd,
            stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        try:
            deadline = time.monotonic() + 45
            while process.poll() is None and time.monotonic() < deadline:
                match = re.search(rb"http://127\.0\.0\.1:(\d+)/", log.read_bytes())
                if match:
                    yield int(match.group(1))
                    return
                time.sleep(0.1)
            raise RuntimeError(f"Local server did not start. {log.read_bytes()!r}")
        finally:
            process.stdin.close()
            try:
                code = process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                # The one-file bootloader has a child. Scope timeout cleanup to this test's PID.
                if process.poll() is None:
                    subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                                   check=True, creationflags=subprocess.CREATE_NO_WINDOW)
                    process.wait(timeout=10)
                raise
            check(code == 0, f"Server exited with code {code}. {log.read_bytes()!r}")


def get(port, path):
    with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as conn:
        conn.request("GET", path)
        response = conn.getresponse()
        check(response.status == 200, f"{path} returned HTTP {response.status}")
        return response.read()


def seed(database):
    # Only the isolated copy's empty database, after the first launch has exited.
    run = dict(name="offline-demo", state="complete", form=None, pages=1, scanned=1,
               total=1, error="", settings=dict(country="US", age="", gender="", pages=1))
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("INSERT INTO listings (fields) VALUES (?)", (json.dumps(LISTING),))
        db.execute("INSERT INTO progress (id, detail) VALUES (1, ?)", (json.dumps(run),))


def run_smoke_test(source):
    with tempfile.TemporaryDirectory(prefix="PenPals smoke ") as folder:
        install = Path(folder) / "Portable app"
        cwd = Path(folder) / "Separate working directory"
        install.mkdir()
        cwd.mkdir()
        exe = Path(shutil.copyfile(source, install / "PenPals.exe"))
        database = install / "data" / "collection.sqlite3"
        result = subprocess.run([exe, "--version"], cwd=cwd, check=True, stdout=subprocess.PIPE,
                                text=True, timeout=45, creationflags=subprocess.CREATE_NO_WINDOW)
        check(result.stdout.strip() == VERSION, f"Unexpected version {result.stdout!r}")
        notices = subprocess.check_output([exe, "--licenses"], cwd=cwd, timeout=45,
                                          creationflags=subprocess.CREATE_NO_WINDOW)
        check(b"Python " in notices and b"PyInstaller " in notices, "Missing license notices")
        with serve(exe, cwd) as port:
            for name in ("index.html", "desk.js", "selection.js", "style.css", "stamp.svg"):
                path = "/" if name == "index.html" else "/" + name
                content = get(port, path).decode("utf-8").replace("\r\n", "\n")
                check(content == (UI / name).read_text(encoding="utf-8"), f"Incorrect asset {name}")
            options = json.loads(get(port, "/api/options"))
            check(options["headers"] == HEADERS and "US" in options["countries"], "Incorrect options")
            records = json.loads(get(port, "/api/records"))
            check(records["run"] is None and not records["count"] and not records["contacts"],
                  "Fresh install contained data")
        check(database.is_file(), "The database did not persist beside the executable")
        seed(database)
        with serve(exe, cwd) as port:
            records = json.loads(get(port, "/api/records"))
            check(records["count"] == 1 and records["run"]["name"] == "offline-demo",
                  "Second launch did not restore the saved run")
            body = get(port, "/download.csv")
            rows = list(csv.reader(io.StringIO(body.decode("utf-8-sig"), newline="")))
            fields = ["name", "country", "age_group", "gender", "content"]
            check(rows == [HEADERS, [""] + [LISTING[k] for k in fields]], "CSV content mismatch")
        check(not any(cwd.iterdir()), "The executable wrote files in the working directory")
        print(f"{VERSION} passed startup, packaged UI, local storage, restart and CSV checks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    run_smoke_test(parser.parse_args().executable)
