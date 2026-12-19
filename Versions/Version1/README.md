# PenPals · Demo 1

**Version 1.0.0-demo.1** · Windows x64 · December 19, 2026

[Download PenPals.exe](./PenPals.exe?raw=true) · 9.48 MiB · Portable, unsigned demo

PenPals lets you search public PenPalsNow ads, read the full messages and save a CSV. It opens in your browser and stores progress on your computer. The executable includes Python and the interface. No installer, Python setup or account is needed to open it.

## First run

1. Save **PenPals.exe** in a folder you can write to, such as a new PenPals folder in Documents.
2. Double-click the file. Keep the terminal window open while using the app. If your browser does not open, copy the full `http://127.0.0.1` address, including the port, from the terminal into Chrome or Edge.
3. For a quick test, choose **United States**, **31-40** and **1 page**, then click **Start search**. A live search needs internet access.
4. Open a row to read its message. Click **Export CSV** for all collected rows. The arrow beside it offers **Messages only**. Filtering the preview leaves the full export unchanged.

The full CSV has six columns in this order.

| Column | What it contains |
| --- | --- |
| Email address | A matching imported address, or an address you select with the bookmark. |
| Name | The public display name for age groups 19 and up, when available. |
| Country | The country shown on the ad. |
| Age | The posted age group, such as 31-40. |
| Gender | The value shown on the ad. |
| Message | The message with paragraph breaks preserved. |

## Where email addresses come from

**Start search** reads public listings and leaves hidden email links alone. To save contacts you have permission to keep, use the **PenPal CSV** bookmark on a results page.

1. In Chrome or Edge, press **Ctrl+Shift+B** if the bookmarks bar is hidden. It appears below the address bar.
2. In the app’s blue panel, hold the left mouse button on **PenPal CSV**, drag it up to the bookmarks bar, then release.
3. Run a search on [PenPalsNow](https://www.penpalsnow.com/do/search.html). On the results page, click the new bookmark.
4. Reveal the email on each selected adult ad. The counter increases when the address appears. For an already visible address, choose **+ Save**. Use **Remove** to deselect.
5. Click **Download CSV** before leaving the page. The browser saves `PenPalsNow-selected.csv`. Selections apply only to that page.
6. To fill matching rows in the app, use **Import contacts** with that file, then **Export CSV**. A new import replaces the previous contact list.

A contact must match a unique, nonempty full message and the supplied listing details. **Not imported** means no contact file is loaded. **No match** means the details could not be matched reliably. **Withheld** applies to the mixed 16–18 group and unrecognized age groups. Missing values remain empty in CSV files.

## Saving, resuming and stopping

- **Pause** saves a partial CSV. **Resume search** continues from the last saved page, even after a restart. Starting another search replaces the saved search and keeps earlier CSV files.
- The app creates `data/` for search progress and `exports/` for completed and paused CSVs beside **PenPals.exe**. Browser downloads go to your browser’s download location.
- Press **Ctrl+C** in the terminal to stop the app. Closing the browser tab leaves it running. If you move the demo, move the entire folder after stopping it to keep your files.
- Contacts stay in memory until removed or the app stops. Reimport them after restarting. Previously saved files retain any exported contact details.

## Demo notes

The program uses the public search layout, which can change. A long search may take hours. If the site asks you to wait, pause and try again later. Recognizable email addresses and handles are redacted in messages. Review free text and contact details before sharing any export.

This build is unsigned. The SHA-256 of the released executable is

```text
dc8e2b81ec24509ee06fdbcc583b0a69480f2d0a8b34f69c4d6ae6edf6da8961
```

From PowerShell in this folder, you can verify the checksum, display the version and read bundled license notices.

```powershell
Get-FileHash .\PenPals.exe -Algorithm SHA256
.\PenPals.exe --version
.\PenPals.exe --licenses
```
