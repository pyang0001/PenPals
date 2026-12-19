"use strict";

const byId = id => document.getElementById(id);
const number = value => value.toLocaleString();
const label = value => value.charAt(0).toUpperCase() + value.slice(1);
const form = byId("filters");
const dialog = byId("dialog");
const start = byId("start");
const resume = byId("resume");
const query = byId("query");
const notice = byId("notice").textContent;
let current, busy = false, page = 1, revision = 0, timer;
let publicNameAges = [];

async function request(path, body) {
  const options = {};
  if (body !== undefined) {
    const file = body instanceof File;
    options.method = "POST";
    options.headers = {"Content-Type": file ? "text/csv" : "application/json"};
    options.body = file ? body : JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch("/api/" + path, options);
  } catch {
    throw new Error("Lost connection to PenPals. Check that the app is running and reload this page.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request failed. Please try again.");
  return data;
}

function message(id, value) {
  byId(id).textContent = value;
  byId(id).hidden = !value;
}

function showPanel(id) {
  for (const section of dialog.querySelectorAll("section")) section.hidden = section.id !== id;
  dialog.setAttribute("aria-labelledby", byId(id).querySelector("h2").id);
  dialog.showModal();
  dialog.scrollTop = 0;
}

function contactFields(row, contacts) {
  const email = row.email || (publicNameAges.length && !publicNameAges.includes(row.age_group)
    ? "Withheld" : contacts ? "No match" : "Not imported");
  let name = row.name;
  if (!name) {
    if (!publicNameAges.length) name = "Restart app";
    else if (!publicNameAges.includes(row.age_group)) name = "Withheld";
    else if (!row.name_checked) name = "Not saved";
    else name = "Unavailable";
  }
  return [email, name];
}

function showListing(row, contacts) {
  byId("detail-title").textContent = row.country || "Listing";
  byId("detail-meta").textContent = [row.age_group, label(row.gender),
    row.last_modified && "Updated " + row.last_modified].filter(Boolean).join("  ·  ");
  const [email, name] = contactFields(row, contacts);
  byId("detail-email").textContent = email;
  byId("detail-name").textContent = name;
  byId("detail-message").textContent = row.content || "No message was published with this ad.";
  showPanel("detail");
}

function addCell(tr, field, fallback = "—") {
  const cell = tr.insertCell();
  cell.textContent = field || fallback;
  if (!field) cell.className = "missing";
  if (field) cell.title = field;
}

function renderRows(data) {
  const fragment = document.createDocumentFragment();
  for (const row of data.rows) {
    const tr = document.createElement("tr");
    const [email, name] = contactFields(row, data.contacts);
    addCell(tr, row.email, email);
    addCell(tr, row.name, name);
    addCell(tr, row.country);
    addCell(tr, row.age_group);
    addCell(tr, label(row.gender));
    const button = document.createElement("button");
    button.className = "snippet";
    button.textContent = row.content || "No message";
    if (!row.content) button.classList.add("missing");
    tr.insertCell().append(button);
    const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    icon.classList.add("icon");
    icon.setAttribute("aria-hidden", "true");
    const use = document.createElementNS(icon.namespaceURI, "use");
    use.setAttribute("href", "#chevron");
    icon.append(use);
    tr.insertCell().append(icon);
    tr.addEventListener("click", () => showListing(row, data.contacts));
    fragment.append(tr);
  }
  byId("rows").replaceChildren(fragment);
  byId("count").textContent = number(data.found);
  byId("rows-view").hidden = byId("pagination").hidden = !data.found;
  byId("empty").hidden = !!data.found;
  if (!data.found) {
    let title = "No listings yet", hint = "Choose your filters and start a search to see the results.";
    if (data.count) {
      title = "No results for this search";
      hint = "Try another name, country, email address or phrase.";
    } else if (data.run?.state === "complete") {
      title = "No matching listings";
      hint = "Try a different country or a wider age group.";
    } else if (data.run?.state === "running") {
      title = "Looking for listings…";
      hint = "Results will appear as each page arrives.";
    }
    byId("empty-title").textContent = title;
    byId("empty-text").textContent = hint;
  }
  const offset = (data.page - 1) * data.pageSize;
  const pages = Math.ceil(data.found / data.pageSize);
  byId("range").textContent = number(offset + 1) + "–" + number(offset + data.rows.length)
    + " of " + number(data.found) + (data.found === 1 ? " listing" : " listings");
  byId("page").textContent = number(data.page) + " / " + number(pages);
  byId("prev").disabled = data.page <= 1;
  byId("next").disabled = data.page >= pages;
  byId("notice").textContent = data.contacts
    ? number(data.contacts) + (data.contacts === 1 ? " contact loaded. " : " contacts loaded. ")
      + number(data.matches) + " of " + number(data.count) + " listings matched. Use Export CSV to save the matches."
    : notice;
  byId("unload").hidden = !data.contacts;
  const download = byId("export");
  download.title = "Export all " + number(data.count) + " collected listings";
  download.setAttribute("aria-disabled", String(!data.count));
  byId("more").disabled = !data.count;
  if (data.count) download.href = "/download.csv";
  else download.removeAttribute("href");
}

function running() {
  return ["running", "pausing"].includes(current?.run?.state);
}

function controls() {
  const run = current?.run;
  const active = running();
  const pausing = run?.state === "pausing";
  for (const select of form.querySelectorAll("select")) select.disabled = busy || active;
  start.disabled = !current || busy || pausing;
  start.querySelector("use").setAttribute("href", active ? "#pause" : "#play");
  start.lastChild.textContent = pausing ? "Pausing…" : active ? "Pause" : "Start search";
  resume.hidden = !["paused", "error"].includes(run?.state);
  resume.disabled = busy;
  resume.textContent = run?.archive_pending ? "Retry save" : "Resume search";
  byId("run").hidden = !run;
  if (!run) return;
  const state = byId("run-state");
  state.className = run.state;
  const capped = run.settings.pages > 0 && run.scanned < run.total;
  byId("status-label").textContent = {
    running: "Searching", pausing: "Pausing", paused: "Paused",
    complete: capped ? "Page limit reached" : "Complete", error: "Stopped"
  }[run.state];
  const pages = number(run.pages) + (run.pages === 1 ? " page" : " pages");
  const total = run.total == null ? "" : "  ·  " + number(run.total) + " matching ads on site";
  byId("progress-copy").textContent = number(run.scanned) + " ads scanned  ·  " + pages + total;
  const progress = byId("progress");
  if (run.total == null) progress.removeAttribute("value");
  else {
    const limit = run.settings.pages;
    progress.max = Math.max(1, limit ? Math.min(run.total, limit * 5) : run.total);
    progress.value = run.state === "complete" ? progress.max : run.scanned;
  }
  message("run-error", run.error);
}

function useSettings(settings) {
  if (!settings) return;
  const pages = byId("pages");
  if (![...pages.options].some(option => Number(option.value) === settings.pages)) {
    pages.add(new Option(number(settings.pages) + " pages", settings.pages));
  }
  for (const key of ["country", "age", "gender", "pages"]) byId(key).value = settings[key];
}

async function refresh() {
  const key = ++revision;
  clearTimeout(timer);
  try {
    const params = new URLSearchParams({page, q: query.value});
    const data = await request("records?" + params);
    if (key !== revision) return;
    if (!current || current.run?.name !== data.run?.name) useSettings(data.run?.settings);
    page = data.page;
    current = data;
    controls();
    renderRows(data);
    message("error", "");
    if (running()) timer = setTimeout(refresh, 2200);
  } catch (err) {
    if (key !== revision) return;
    message("error", err.message);
    if (running()) timer = setTimeout(refresh, 5000);
  }
}

async function change(action, body = {}, importing = false) {
  if (busy) return;
  busy = true;
  ++revision;
  clearTimeout(timer);
  controls();
  byId("attach").disabled = byId("unload").disabled = true;
  try {
    await request(action, body);
    if (importing) dialog.close();
    if (action === "search") {
      page = 1;
      query.value = "";
    }
    await refresh();
  } catch (err) {
    message(importing ? "file-error" : "error", err.message);
    if (running()) timer = setTimeout(refresh, 3000);
  } finally {
    busy = false;
    byId("attach").disabled = byId("unload").disabled = false;
    controls();
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  if (start.disabled) return;
  if (running()) return change("pause");
  if (!resume.hidden && !confirm("Replace the unfinished search? Saved rows will remain in the exports folder, but you won’t be able to resume this search.")) return;
  const settings = Object.fromEntries(new FormData(form));
  settings.pages = Number(settings.pages);
  change("search", settings);
});
resume.onclick = () => {
  useSettings(current.run.settings);
  change("resume");
};
query.oninput = () => {
  page = 1;
  ++revision;
  clearTimeout(timer);
  timer = setTimeout(refresh, 220);
};
for (const [id, delta] of [["prev", -1], ["next", 1]]) {
  byId(id).onclick = () => {
    page += delta;
    refresh();
    byId("results-label").scrollIntoView({block: "nearest"});
  };
}

function menu(open) {
  byId("formats").hidden = !open;
  byId("more").setAttribute("aria-expanded", String(open));
}
byId("more").onclick = () => menu(byId("formats").hidden);
document.addEventListener("click", event => {
  if (!byId("more").contains(event.target)) menu(false);
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape") menu(false);
});
byId("guide").onclick = () => showPanel("instructions");
byId("capture-guide").onclick = () => showPanel("bookmark-help");
byId("bookmark").onclick = event => {
  event.preventDefault();
  showPanel("bookmark-help");
};
byId("close").onclick = () => dialog.close();
byId("import").onclick = () => {
  byId("file").value = "";
  message("file-error", "");
  showPanel("contact-panel");
};
byId("attach").onclick = () => {
  const file = byId("file").files[0];
  if (!file) return message("file-error", "Choose your contact CSV first.");
  if (file.size > 32 * 1024 * 1024) return message("file-error", "Choose a file no larger than 32 MiB.");
  change("contacts", file, true);
};
byId("unload").onclick = () => change("clear-contacts", {}, true);

async function init() {
  try {
    const options = await request("options");
    publicNameAges = options.publicNameAges || [];
    if (typeof makePenPalBookmark === "function" && publicNameAges.length && options.headers) {
      const bookmark = byId("bookmark");
      bookmark.href = makePenPalBookmark(publicNameAges, options.headers);
      bookmark.hidden = false;
    } else {
      byId("restart").hidden = false;
    }
    if (!options.headers?.includes("Name")) byId("full-format").textContent = "All five columns";
    for (const [key, name] of Object.entries(options.countries)) byId("country").add(new Option(name, key));
    for (const age of options.ages) byId("age").add(new Option(age || "All ages", age));
    for (const gender of options.genders) byId("gender").add(new Option(label(gender) || "All genders", gender));
    await refresh();
  } catch (err) {
    message("error", err.message);
  }
}
init();
