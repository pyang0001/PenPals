"use strict";

// This function travels in the bookmark. It has no connection to the app
// server and runs only while the user has the current results page open.
function installPenPalCSV(adultGroups, headers) {
  const id = "penpal-desk-selection";
  if (document.getElementById(id)) return;

  function visible(node) {
    if (!node?.isConnected || node.closest("[hidden],[aria-hidden=true]")) return false;
    const style = getComputedStyle(node);
    return style.visibility === "visible" && node.getClientRects().length > 0 &&
      (!node.checkVisibility || node.checkVisibility({opacityProperty: true, visibilityProperty: true}));
  }
  function text(node) {
    return visible(node) ? node.innerText.replace(/\r/g, "").trim() : "";
  }
  function flatten(value) {
    return value.replace(/\s+/g, " ").trim();
  }
  function redact(value) {
    return value.replace(/[\p{L}\p{N}_.!#$%&'*+/=?^\x60{|}~-]{1,128}\s*(?:[@＠]|\[\s*at\s*\]|\(\s*at\s*\))\s*[\p{L}\p{N}_-]+(?:(?:[.．]|\s+[.．]\s*|\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\))\s*)[\p{L}\p{N}_-]+)+/giu, "[email removed]")
      .replace(/(?<!\S)[^\s@＠]*[@＠](?:\S*[\p{L}\p{N}_@＠])?/gu, "[contact removed]");
  }
  function findFields(ad) {
    const fields = new Map();
    for (const label of ad.querySelectorAll(".ppadkey")) {
      if (label.closest("td") !== ad) continue;
      const key = flatten(text(label)).toLowerCase().replace(/\s*:$/, "").replace("e-mail", "email");
      if (key) fields.set(key, label);
    }
    return fields;
  }
  function field(fields, name) {
    const node = fields.get(name)?.nextElementSibling;
    return node?.matches(".ppadvaluebold,.ppadvalue") ? flatten(text(node)) : "";
  }
  // Use the rendered E-Mail Address line only. Never look in attributes,
  // other fields, scripts, the message or hidden links for an address.
  function visibleAddress(label) {
    if (!visible(label)) return "";
    let value = "";
    for (let part = label.nextSibling; part; part = part.nextSibling) {
      if (part.nodeType === Node.TEXT_NODE) value += part.nodeValue;
      if (part.nodeType !== Node.ELEMENT_NODE) continue;
      if (part.matches("br,.ppadkey,address,p,.ppadvaluemsg") || part.querySelector(".ppadkey")) break;
      value += text(part);
    }
    const email = value.trim();
    const syntax = /^[a-z0-9!#$%&'*+/=?^\x60{|}~.-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*\.[a-z]{2,63}$/i;
    if (email.length > 254 || !syntax.test(email) || /^\.|\.\.|\.@/.test(email)) return "";
    const [user, host] = email.split("@");
    if (user.length > 64 || /(^|\.)(invalid|test|localhost|example|example\.(com|net|org))$/i.test(host)) return "";
    return email;
  }
  function listing(entry) {
    const {ad, message, label} = entry;
    if (!visible(ad) || !ad.contains(label) || !ad.contains(message) ||
        ad.querySelectorAll(".ppadvaluemsg").length !== 1) return null;
    const fields = findFields(ad);
    const age = field(fields, "age group");
    if (fields.get("email address") !== label || !adultGroups.includes(age)) return null;
    const name = field(fields, "name");
    const country = text(ad.querySelector("address .ppadvalue")).split("\n").filter(s => s.trim()).pop() || "";
    return [
      visibleAddress(label), redact(name) === name ? name : "", flatten(country), age,
      field(fields, "gender"), redact(text(message).split("\n").map(flatten).join("\n"))
    ];
  }
  function saveCSV(rows) {
    const quote = value => {
      const safe = /^[\t\r\n]|^\s*[=+\-@＝＋－＠]/u.test(value) ? "'" + value : value;
      return '"' + safe.replace(/"/g, '""') + '"';
    };
    const csv = [headers, ...rows].map(row => row.map(quote).join(",")).join("\r\n") + "\r\n";
    const url = URL.createObjectURL(new Blob(["\uFEFF", csv], {type: "text/csv;charset=utf-8"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = "PenPalsNow-selected.csv";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  const panel = document.createElement("aside");
  panel.id = id;
  panel.style.cssText = "position:fixed;z-index:2147483647;right:16px;bottom:16px;max-width:calc(100vw - 32px)";
  const shadow = panel.attachShadow({mode: "open"});
  const box = document.createElement("div");
  box.style.cssText = "font:14px/1.45 system-ui,sans-serif;color:#192943;background:white;padding:16px;box-sizing:border-box;width:302px;max-width:100%;box-shadow:0 4px 26px #142f5430;border:1px solid #cbd5e4;border-radius:14px;text-align:left";
  shadow.append(box);
  function button(caption) {
    const node = document.createElement("button");
    node.type = "button";
    node.textContent = caption;
    node.style.cssText = "font:600 13px system-ui,sans-serif;padding:7px 11px;cursor:pointer;color:#2947ba;background:#edf2ff;border:1px solid #cbd7ff;border-radius:7px";
    return node;
  }
  const title = document.createElement("strong");
  title.textContent = "PenPal CSV";
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  status.style.cssText = "margin:8px 0 14px;font-size:13px";
  const close = button("Close");
  const download = button("Download CSV");
  download.style.cssText += ";background:#3057d6;color:white;margin-right:8px;border-color:#3057d6";
  const entries = [];
  const listeners = new AbortController();
  box.append(title, status, download, close);
  document.body.append(panel);

  function refresh(note) {
    const count = entries.filter(e => e.row).length;
    const waiting = entries.some(e => e.timer);
    title.textContent = "PenPal CSV · " + count + " selected";
    status.textContent = waiting ? "Waiting for the address to appear…" : note;
    download.disabled = waiting || !count;
    download.style.opacity = download.disabled ? ".5" : "1";
  }
  function reset(entry) {
    clearInterval(entry.timer);
    entry.timer = null;
    entry.row = null;
    entry.button.textContent = "+ Save";
    entry.button.setAttribute("aria-pressed", "false");
  }
  function select(entry, wait) {
    if (entry.timer || entry.row) return;
    const until = Date.now() + (wait ? 12000 : 0);
    const check = () => {
      const row = listing(entry);
      if (row?.[0]) {
        reset(entry);
        entry.row = row;
        entry.button.textContent = "✓ Remove";
        entry.button.setAttribute("aria-pressed", "true");
        refresh("Download this page’s selections before moving to another page.");
      } else if (!row || Date.now() >= until) {
        reset(entry);
        refresh("No visible address found. Reveal it on the site, then choose + Save on that ad.");
      }
    };
    if (wait) {
      entry.timer = setInterval(check, 200);
      entry.button.textContent = "Cancel";
      refresh();
    } else check();
  }

  for (const message of document.querySelectorAll(".ppadvaluemsg")) {
    const ad = message.closest("td");
    if (!ad || ad.querySelectorAll(".ppadvaluemsg").length !== 1) continue;
    const fields = findFields(ad);
    const label = fields.get("email address");
    if (!label || !adultGroups.includes(field(fields, "age group"))) continue;
    const toggle = button("+ Save");
    toggle.style.cssText += ";font-size:11px;padding:2px 6px;margin-right:6px";
    toggle.setAttribute("aria-pressed", "false");
    const entry = {ad, label, message, button: toggle, row: null, timer: null};
    entries.push(entry);
    label.before(toggle);
    toggle.onclick = event => {
      if (!event.isTrusted) return;
      if (entry.row || entry.timer) {
        reset(entry);
        refresh("Selection removed. Choose + Save to include it again.");
      } else select(entry, false);
    };
    ad.addEventListener("click", event => {
      if (!event.isTrusted) return;
      const link = event.target.closest(".showemail");
      if (link && link.closest("td") === ad && /hidden|show e-?mail/i.test(text(link))) {
        select(entry, true);
      }
    }, {capture: true, signal: listeners.signal});
  }
  refresh(entries.length
    ? "Click the site’s reveal link to select an adult contact. For an already visible address, choose + Save."
    : "No eligible ads found. Open a search results page with age groups 19 and up.");
  download.onclick = event => {
    if (!event.isTrusted || download.disabled) return;
    const rows = [];
    for (const entry of entries) {
      if (!entry.row) continue;
      const fresh = listing(entry);
      if (!fresh || fresh.some((v, i) => v !== entry.row[i])) {
        reset(entry);
        refresh("An ad changed and was removed. Check your selections before downloading again.");
        return;
      }
      rows.push(fresh);
    }
    if (rows.length) saveCSV(rows);
  };
  close.onclick = () => {
    listeners.abort();
    for (const entry of entries) {
      reset(entry);
      entry.button.remove();
    }
    panel.remove();
  };
}

function makePenPalBookmark(ages, headers) {
  function onSearchPage(install, allowed, columns) {
    if (!["https://penpalsnow.com", "https://www.penpalsnow.com"].includes(location.origin) ||
        location.pathname !== "/do/search.html") {
      alert("Open PenPalsNow search results before using PenPal CSV.");
      return;
    }
    install(allowed, columns);
  }
  const source = "(" + onSearchPage + ")(" + installPenPalCSV + "," +
    JSON.stringify(ages) + "," + JSON.stringify(headers) + ")";
  return "javascript:" + encodeURIComponent(source);
}
