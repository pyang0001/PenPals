# PenPals

**Windows demo** · [Download PenPals.exe](./Versions/Version1/PenPals.exe?raw=true) or read the [Demo 1 quick start](./Versions/Version1/README.md). The portable version includes Python. Save it in a writable folder and double-click it.

A local Python app that collects public [PenPalsNow ads](https://www.penpalsnow.com/do/search.html) and saves them as UTF-8 CSV files. It uses Python 3.10 or newer and the standard library. No packages or browser extensions are required.

## Run the source on Windows

1. Double-click **Start PenPals.cmd**. Keep the terminal open. If the browser does not open, use the local address printed in the terminal.
2. Select **United States**, or choose a different country filter. Adjust **Age group**, **Gender** and **Page limit**. Pick **All pages** to follow each available results page. A new installation defaults to one page. Reopening the app restores the last search.
3. Click **Start search**. Progress refers to the selected page limit. The site-wide match count can be larger. A full search may take hours.
4. Open a row to see the complete message and contact details. Search the preview by country, message text, display name or imported email.
5. Click **Export CSV** to download all collected rows, including rows outside the current preview. The arrow beside it also offers **Messages only**, which skips empty messages.

To pause, click **Pause** and let the current page finish. Use **Resume search** to continue. Press Ctrl+C in the terminal to stop the app. Closing the browser tab alone leaves the Python process running. Only one process can use this project folder at a time.

## Save selected emails on the current page

The **PenPal CSV** bookmark creates a six-column file directly from ads you choose on a PenPalsNow search results page. You can use this on its own without starting a search in the local app.

1. Open the app in Chrome or Edge. If an old copy is running, pause it, press Ctrl+C in its terminal, then reopen **Start PenPals.cmd**.
2. Show the bookmarks bar with **Ctrl+Shift+B** if needed. Drag **PenPal CSV** from the blue panel to the bar, replacing any earlier copy.
3. Open [PenPalsNow search](https://www.penpalsnow.com/do/search.html), run a search, then click the new bookmark on the results page.
4. Click the site's **Hidden, click here to show e-mail** link for each adult contact you have permission to save. Wait for the selected count to update. For an already visible address, choose **+ Save** beside that ad. Choose **Remove** to deselect it.
5. Click **Download CSV** in the floating panel before leaving the results page. Your browser saves `PenPalsNow-selected.csv`. Closing the panel or leaving the page clears the selections.

The bookmark runs on the current search results page. It never opens a hidden link, follows another page, or sends the file to a server. It checks the displayed email field, ignores addresses in other fields, and excludes unknown ages and the mixed 16–18 group. If the page changes before you save, check the remaining selections and download again.

To see emails in the local app too, use **Import contacts** with the bookmark file and then **Export CSV**. Imports replace the previously loaded contacts. An ad with an empty message can be saved in the bookmark download but cannot be matched to a local row.

## CSV fields

| Column | Source |
| --- | --- |
| Email address | The selected ad’s displayed address in a bookmark download. The local app fills this field from an imported file. |
| Name | The ad’s public display name for age groups 19 and up. An optional matched contact can supply a missing name. |
| Country | The country line of the public ad. |
| Age | The published age group, such as 31-40. |
| Gender | The public gender field, if present. |
| Message | The public message with paragraph breaks preserved. Blank messages retain a row in the six-column file. |

The collector never clicks hidden email links. It redacts recognizable email addresses and @ handles in messages. Other personal details may still appear in free text. Review exports before sharing them. Cells with formula-like prefixes are escaped with a leading apostrophe.

## Optional contact import

Use **Import contacts** with a UTF-8 CSV that you have permission to use. The file can be up to 32 MiB. It needs one **Email address** column and one **Message** column. Include **Name** to show a name with a matched email. **Email**, **Content** and **Display name** are accepted aliases. You can also use a copy of a six-column export as your template.

The app shows **Not imported** when no contact file is loaded and **No match** when the file has no unique match. **Withheld** means the age group includes minors or is unknown. **Not saved** indicates an older listing without a stored Name field. **Unavailable** means the public name was missing or looked like contact information. These labels stay out of the CSV.

Public names come only from the ad’s Name field. The app never guesses a name from the message. Public display names take precedence over imported names. Resuming follows the saved next page and does not revisit earlier pages.

Matching compares full message text after collapsing whitespace. Capitalization and punctuation must match. Bookmark files also check the age group, country, gender and available display names against the local listing. Blank messages, conflicting addresses, invalid email formats, reserved example domains and duplicate messages in the collected results do not receive an address. An earlier match can disappear if a later page contains the same message. A text match does not establish identity.

The app keeps imported contacts in memory until you remove or replace them or stop Python. Contacts stay on your computer. CSVs saved while contacts are loaded include matching names and addresses. If you change contacts after a search has completed, use **Export CSV** to download a fresh copy. Previous files remain unchanged.

## Progress and recovery

- The current search and its next page are saved to `data/collection.sqlite3` after each successful page. After an interruption, reopen the app and resume. Reimport contacts if needed.
- Completed searches are saved in `exports/`. Pausing writes a separate file with `-partial-` and the number of ads scanned. Starting another search replaces the current search and preserves existing CSVs.
- If a CSV write fails, check folder permissions and free space, then click **Retry save**. If the search was paused, click **Resume search** afterwards.
- The app waits between requests, retries temporary connection failures, and stops if the site requests a break or sends an unexpected page. Exports contain public ads, which can change or repeat as the site updates. They are not a directory of registered users.
- The app listens only on the local computer. The database and CSVs are excluded from Git.

## Command line

Run these commands from the project folder in PowerShell. Close the existing app before using another mode.

```powershell
# Start the browser interface
python -B app.py

# Collect two pages of public US ads and print the saved file path
python -B app.py --run --country US --pages 2

# Follow all available results pages for a specific search
python -B app.py --run --country US --age 31-40 --gender female --pages 0

# Add a local, authorized contact file during a new search
python -B app.py --run --country US --pages 2 --contacts "contacts.csv"

# Continue the saved search with its original filters and page limit
python -B app.py --resume

# List supported filters and options
python -B app.py --help
```

## Code and tests

- `app.py` runs the local server and command line. The browser files are in `ui/`.
- `penpals.py` implements public search, pagination, pause and resume in `Collector`.
- `penpals_parser.py` reads the visible fields in `_SearchParser` and validates each page in `parse_page`.
- `penpals_csv.py` handles contact matching and both CSV formats.
- `ui/selection.js` builds the PenPal CSV bookmark and handles individual selections.

Run the offline Python tests with `python -B -m unittest discover -v`. If Node.js is available, use `node --test test_selection.js` for the standalone bookmark tests.

## Build and verify the portable Windows demo

The first release was built with CPython 3.12.10 x64 and PyInstaller 6.22.3. Run these commands in PowerShell from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r tools\requirements-build.txt
.\.venv\Scripts\python.exe -B tools\build_release.py
.\.venv\Scripts\python.exe -B tools\test_release.py dist\PenPals.exe
```

The build creates `dist/PenPals.exe` and leaves the releases in `Versions/` unchanged. The smoke test runs an isolated copy, checks the interface and verifies persistence and CSV downloads with a fictional listing. It makes no requests to PenPalsNow.
