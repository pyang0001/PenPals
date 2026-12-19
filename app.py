"""Run the browser UI or collect public search results from the command line."""

import argparse
import json
import os
import sys
import threading
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from penpals import AGES, BUNDLE_ROOT, COUNTRIES, GENDERS, ROOT, Collector, Search
from penpals_csv import HEADERS
from penpals_parser import ADULT_GROUPS


VERSION = "1.0.0-demo.1"
STATIC = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/selection.js": ("selection.js", "text/javascript"),
          "/desk.js": ("desk.js", "text/javascript"), "/stamp.svg": ("stamp.svg", "image/svg+xml")}
CONTACT_LIMIT = 32 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Search text can be personal. Do not log requests.
        pass

    def send_data(self, body, mime, code=200, filename=None):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; "
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data, code=200):
        self.send_data(json.dumps(data, ensure_ascii=False).encode(), "application/json", code)

    def dispatch(self):
        host = self.headers.get("Host")
        port = self.server.server_port
        if (host not in {f"127.0.0.1:{port}", f"localhost:{port}"} or
                self.headers.get("Origin") not in {None, "http://" + host}):
            return self.send_json({"error": "Use the address shown in the PenPals window."}, 403)
        try:
            if self.command == "GET":
                self.read_data()
            else:
                self.update()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except (ValueError, RecursionError) as exc:
            self.send_json({"error": str(exc) or "Check the inputs."}, 400)
        except Exception as exc:
            self.send_json({"error": f"Local operation failed ({type(exc).__name__}). Check folder access."}, 500)

    do_GET = do_POST = dispatch

    def read_data(self):
        url = urlsplit(self.path)
        args = parse_qs(url.query)
        if url.path in STATIC:
            filename, mime = STATIC[url.path]
            self.send_data((BUNDLE_ROOT / "ui" / filename).read_bytes(), mime)
        elif url.path == "/api/options":
            self.send_json(dict(countries=COUNTRIES, ages=AGES, genders=GENDERS,
                                headers=HEADERS, publicNameAges=ADULT_GROUPS))
        elif url.path == "/api/records":
            page = int(args.get("page", ["1"])[0])
            query = args.get("q", [""])[0][:200]
            self.send_json(self.server.collector.view(page, query))
        elif url.path == "/download.csv":
            name, raw = self.server.collector.export(args.get("format") == ["messages"])
            self.send_data(raw, "text/csv", filename=name)
        else:
            self.send_json({"error": "Page not found."}, 404)

    def update(self):
        if self.path not in {"/api/search", "/api/pause", "/api/resume", "/api/contacts", "/api/clear-contacts"}:
            return self.send_json({"error": "Unknown action."}, 404)
        is_file = self.path == "/api/contacts"
        if self.headers.get_content_type() != ("text/csv" if is_file else "application/json"):
            return self.send_json({"error": "Unexpected input type."}, 415)
        size = int(self.headers.get("Content-Length", "0"))
        if size <= 0 or size > (CONTACT_LIMIT if is_file else 4096):
            return self.send_json({"error": "Empty or oversized input. CSV limit is 32 MiB."}, 413)
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise ValueError("Incomplete input.")
        collector = self.server.collector
        if is_file:
            collector.contacts_from(raw)
        else:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("Expected an object.")
            if self.path == "/api/search":
                collector.start(Search(data.get("country", "US"), data.get("age", ""),
                                       data.get("gender", ""), data.get("pages", 0)))
            elif self.path == "/api/resume":
                collector.start()
            elif self.path == "/api/pause":
                collector.stop()
            else:
                collector.contacts_from(None)
        self.send_json({"ok": True})


@contextmanager
def workspace_lock():
    """Keep two app instances from replacing each other's progress."""
    folder = ROOT / "data"
    folder.mkdir(exist_ok=True)
    with (folder / "app.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("PenPals is already running. Use the open window or stop it with Ctrl+C first.")
        yield


def cli(args, collector):
    if args.contacts:
        if args.contacts.stat().st_size > CONTACT_LIMIT:
            raise ValueError("Choose a contact CSV no larger than 32 MiB.")
        collector.contacts_from(args.contacts.read_bytes())
    collector.start(None if args.resume else Search(args.country, args.age, args.gender, args.pages))
    last = -1
    while collector.worker.is_alive():
        collector.wait(1)
        info = collector.view()
        if info["count"] != last:
            print(f'{info["count"]} rows saved', flush=True)
            last = info["count"]
    state = collector.view()
    if state["run"]["error"]:
        raise ValueError(state["run"]["error"])
    if state["count"]:
        run = state["run"]
        suffix = f'-partial-{run["scanned"]}' if run["state"] == "paused" else ""
        print(ROOT / "exports" / (run["name"] + suffix + ".csv"))
        if suffix:
            print("Saved partial results. Run with --resume again to continue searching.")
    else:
        print("No matching public listings.")


def stop_on_eof(server):
    """Let a parent process stop the local server cleanly by closing its pipe."""
    while sys.stdin.buffer.read(1):
        pass
    server.shutdown()


def main():
    parser = argparse.ArgumentParser(description="PenPals public listings and CSV export")
    parser.add_argument("--version", action="version", version=f"PenPals {VERSION}")
    parser.add_argument("--stop-on-eof", action="store_true", help=argparse.SUPPRESS)
    if getattr(sys, "frozen", False):
        parser.add_argument("--licenses", action="store_true", help="Show bundled third-party license notices")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="Run one search without the UI")
    mode.add_argument("--resume", action="store_true", help="Resume the last interrupted search without the UI")
    parser.add_argument("--country", choices=COUNTRIES, default="US")
    parser.add_argument("--age", choices=AGES, default="")
    parser.add_argument("--gender", choices=GENDERS, default="")
    parser.add_argument("--pages", type=int, default=1, help="CLI page limit. Use 0 for all results.")
    parser.add_argument("--contacts", type=Path, help="Authorized CSV with Email address, Message and optional Name")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if getattr(args, "licenses", False):
        sys.stdout.buffer.write((BUNDLE_ROOT / "licenses.txt").read_bytes())
        return
    if args.contacts and not (args.run or args.resume):
        parser.error("--contacts requires --run or --resume. In the UI, use Import contacts.")
    with workspace_lock():
        collector = Collector()
        try:
            if args.run or args.resume:
                cli(args, collector)
                return
            with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
                server.collector = collector
                url = f"http://127.0.0.1:{server.server_port}/"
                print(f"PenPals {VERSION} is running at {url}\n"
                      f"CSV folder: {ROOT / 'exports'}\n"
                      "Keep this window open. Press Ctrl+C to stop.", flush=True)
                if args.stop_on_eof:
                    threading.Thread(target=stop_on_eof, args=(server,), daemon=True).start()
                if not args.no_browser:
                    webbrowser.open(url)
                server.serve_forever()
        except KeyboardInterrupt:
            print("Stopping after the current page.")
        except (ValueError, OSError, OverflowError) as exc:
            sys.exit(str(exc))
        finally:
            collector.close()


if __name__ == "__main__":
    main()
