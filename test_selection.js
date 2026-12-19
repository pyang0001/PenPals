"use strict";

// Run the packaged bookmark with small in-memory DOM fixtures. No browser or network.
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const source = fs.readFileSync(__dirname + "/ui/selection.js", "utf8");
const headers = ["Email address", "Name", "Country", "Age", "Gender", "Message"];
const bookmark = vm.runInNewContext(source + '\nmakePenPalBookmark(["31-40","50+"], headers)', {headers});
assert.ok(bookmark.startsWith("javascript:"));
const script = decodeURIComponent(bookmark.slice("javascript:".length));
const location = {origin: "https://www.penpalsnow.com", pathname: "/do/search.html"};

function element(innerText = "") {
  return {
    innerText, style: {}, isConnected: true, children: [], nodeType: 1,
    append(...nodes) { this.children.push(...nodes); },
    attachShadow() { return this.shadow = element(); },
    setAttribute(key, value) { this[key] = value; },
    remove() { this.isConnected = false; },
    closest() { return null; }, matches() { return false; },
    getClientRects() { return [1]; },
    querySelector() { return null; }
  };
}

function ad(age) {
  const cell = element();
  const label = value => Object.assign(element(value), {closest: selector => selector === "td" ? cell : null});
  const message = label('A "letter",\nwith two lines.');
  const name = label("Name:");
  const group = label("Age Group:");
  const gender = label("Gender:");
  const email = label("E-Mail Address:");
  const address = label("Hidden, click here to show e-mail");
  address.closest = selector => selector === "td" ? cell : selector === ".showemail" ? address : null;
  address.nextSibling = Object.assign(element("other@sampleletters.co"), {matches: () => true});
  email.nextSibling = address;
  for (const [field, value] of [[name, "Zoë"], [group, age], [gender, "female"]]) {
    field.nextElementSibling = Object.assign(element(value), {matches: () => true});
  }
  const result = {cell, address, message};
  email.before = button => { result.button = button; };
  cell.querySelectorAll = selector => selector === ".ppadkey" ? [name, group, gender, email] : [message];
  cell.querySelector = () => element("Town\nUnited States");
  cell.contains = node => [message, email].includes(node);
  cell.addEventListener = (_, fn) => { result.reveal = isTrusted => fn({target: address, isTrusted}); };
  return result;
}

function run(ads) {
  const body = element();
  const ticks = new Set();
  let saved;
  const document = {
    body,
    createElement: tag => Object.assign(element(), {click() { assert.equal(tag, "a"); }}),
    getElementById: () => null,
    querySelectorAll: () => ads.map(ad => ad.message)
  };
  vm.runInNewContext(script, {
    document, location, AbortController, Blob, Node: {TEXT_NODE: 3, ELEMENT_NODE: 1},
    getComputedStyle: () => ({visibility: "visible"}),
    setInterval(fn) { ticks.add(fn); return fn; },
    clearInterval(fn) { ticks.delete(fn); },
    setTimeout() {},
    URL: {createObjectURL(blob) { saved = blob; return "blob:offline"; }}
  });
  const [title, status, download, close] = body.children[0].shadow.children[0].children;
  return {title, status, download, close, file: () => saved, tick: () => ticks.forEach(fn => fn())};
}
const click = button => button.onclick({isTrusted: true});

test("bookmark is limited to the site's HTTPS search page", () => {
  for (const wrong of [{...location, origin: "https://other.example.org"}, {...location, pathname: "/"}]) {
    let warnings = 0;
    vm.runInNewContext(script, {location: wrong, alert() { warnings++; }});
    assert.equal(warnings, 1);
  }
});

test("a trusted click waits for the visible email and exports only selected adult ads", async () => {
  const first = ad("31-40"), other = ad("50+"), mixed = ad("16-18"), unknown = ad("");
  const ui = run([first, other, mixed, unknown]);
  assert.equal(mixed.button, undefined);
  assert.equal(unknown.button, undefined);
  assert.ok(ui.download.disabled);
  first.reveal(false);
  assert.equal(first.button.textContent, "+ Save");
  click(first.button);
  assert.ok(ui.download.disabled);
  first.reveal(true);
  ui.tick();
  assert.equal(first.button.textContent, "Cancel");
  assert.ok(ui.download.disabled);
  first.address.innerText = "qa+pen@sampleletters.co";
  ui.tick();
  assert.equal(ui.download.disabled, false);
  other.address.innerText = "omit@sampleletters.co";
  click(other.button);
  assert.match(ui.title.textContent, /2 selected/);
  click(other.button);
  click(ui.download);
  const file = ui.file();
  assert.equal(await file.text(), '"Email address","Name","Country","Age","Gender","Message"\r\n' +
    '"qa+pen@sampleletters.co","Zoë","United States","31-40","female","A ""letter"",\nwith two lines."\r\n');
  click(ui.close);
  assert.equal(first.button.isConnected, false);
});

test("reserved, hidden, changed and unselected contacts never leak into a download", () => {
  const first = ad("31-40");
  const ui = run([first]);
  for (const address of ["qa@example.invalid", "invalid", "a@site.co b@site.co"]) {
    first.address.innerText = address;
    click(first.button);
    assert.ok(ui.download.disabled);
  }
  first.address.innerText = "qa+pen@sampleletters.co";
  first.address.getClientRects = () => [];
  click(first.button);
  assert.ok(ui.download.disabled);
  first.address.getClientRects = () => [1];
  click(first.button);
  assert.equal(ui.download.disabled, false);
  first.message.innerText = "Different listing";
  click(ui.download);
  assert.equal(ui.file(), undefined);
  assert.ok(ui.download.disabled);
  assert.match(ui.status.textContent, /changed/);
});
