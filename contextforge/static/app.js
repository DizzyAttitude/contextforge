"use strict";
// State, actions and keys. views.js draws; the server decides.
async function api(path, body) {
  const r = await fetch("/api/" + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "Something went wrong.");
  return d;
}

let toastTimer;
function toast(text, act, label) {
  toastEl.innerHTML = `<span>${esc(text)}</span>${act ? `<button class="text" data-act="${act}">${label}</button>` : ""}`;
  toastEl.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toastEl.classList.remove("on"), act ? 8000 : 5000);
}

async function load() {
  S.data = await api("state");
  const cs = S.data.conversations, ids = cs.map((c) => c.id);
  S.pair = S.pair.map((id) => (ids.includes(id) ? id : null));
  S.asked = []; // the chats may have changed, so an unfinished search starts over
  if (!cs.some((c) => c.project === S.project)) S.project = [...cs].sort((a, b) => (b.updated ?? 0) - (a.updated ?? 0))[0]?.project ?? null;
  if (!S.pair[0] || !S.pair[1]) { // start with a chat and its branch, if there is one
    const here = cs.filter((c) => c.project === S.project), kid = here.find((c) => conv(c.forked_from) && (!S.pair[0] || c.forked_from === S.pair[0]));
    if (!S.pair[0] && !S.pair[1] && kid) S.pair = [kid.forked_from, kid.id];
    for (const i of [0, 1]) S.pair[i] ??= (i && kid && !S.pair.includes(kid.id) ? kid.id : null) ?? [...here, ...cs].find((c) => !S.pair.includes(c.id))?.id ?? null;
  }
  if (!ids.includes(S.chat)) S.chat = S.pair[0];
  if (!S.data.contexts.some((c) => c.id === S.ctx)) S.ctx = S.data.contexts.at(-1)?.id ?? null;
  const known = new Set(pair().flatMap((id) => conv(id).memories.map((m) => m.id)));
  for (const k of ["picks", "keep", "settled"]) S[k] = new Set([...S[k]].filter((p) => known.has(p)));
  await refresh();
}

let turn = 0;
async function refresh() {
  const mine = ++turn, any = S.data.conversations.length > 0, review = any && S.view === "review", next = { diff: null, prev: null, bis: null, map: null };
  if (review && branching()) next.diff = await api("branches", { a: S.pair[0], b: S.pair[1], picks: [...S.picks], keep: [...S.keep], settled: [...S.settled] });
  else if (review) {
    if (!S.ctx) { S.ctx = (await api("context", { title: "Merged context" })).id; S.data = await api("state"); }
    next.prev = await api("preview", { context: S.ctx, conversations: pair(), picks: [...S.picks], choices: S.choices });
  } else if (any && S.view === "bisect") next.bis = await api("bisect", { conversation: S.chat, ...S.asked.at(-1) });
  else if (any && S.view === "map") next.map = (await api("map?project=" + encodeURIComponent(S.project ?? ""))).chats;
  if (mine !== turn) return; // a newer click already asked again
  Object.assign(S, next);
  render();
}

function render() {
  const at = document.activeElement, focus = at?.dataset?.k, act = at?.closest?.("[data-row]")?.dataset.row, go = at?.dataset?.go;
  document.querySelectorAll("nav button").forEach((b) => (b.dataset.view === S.view ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
  document.body.classList.toggle("bare", !S.data.conversations.length);
  $("#tree").innerHTML = treeView();
  main.innerHTML = !S.data.conversations.length ? emptyView() : { map: mapView, review: S.diff ? reviewView : collectView, bisect: bisectView, history: historyView }[S.view]();
  main.querySelectorAll("[data-mixed]").forEach((b) => (b.indeterminate = true));
  const row = act && main.querySelector(`[data-row="${CSS.escape(act)}"]`);
  if (focus) document.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  else if (row) ((go && $(`[data-go="${go}"]`, row)) || row).focus({ preventScroll: true });
  coach();
}

/* ---------- picking ---------- */
// Choosing one side of a difference drops the other side.
function pick(id, on) {
  S.picks[on ? "add" : "delete"](id);
  S.settled[on ? "add" : "delete"](id); // looked at one by one, so it may contradict or be unconfirmed
  S.keep.delete(id);
  if (on) for (const c of S.diff?.clashes ?? []) if (c.a === id || c.b === id) { const other = c.a === id ? c.b : c.a; for (const k of ["picks", "keep", "settled"]) S[k].delete(other); }
}

async function decide(row, go) {
  const [a, b] = row.ids, was = row.ids.map((i) => S.picks.has(i));
  S.cur = row.key;
  if (go === "out") {
    for (const i of row.ids) pick(i, false);
    const sides = row.clash ? [0, 1] : [row.side];
    for (const [n, s] of sides.entries()) await api("leave-out", { memory: row.ids[n], from: S.pair[s], into: S.pair[1 - s], on: !row.out });
    if (!row.out) { S.cur = near(row.key); toast("Left out. You find it at the end of the list.", "undo-out", "Put back"); S.lastOut = row; }
    S.data = await api("state");
  } else if (row.clash) {
    if (go === "both") { const on = !(was[0] && was[1]); pick(a, false); pick(b, false); if (on) for (const i of row.ids) for (const k of ["picks", "keep", "settled"]) S[k].add(i); }
    else { const id = go === "right" ? a : b, on = !(S.picks.has(id) && !S.keep.has(id)); pick(a, false); pick(b, false); pick(id, on); }
  } else if (go === "both") {
    if (!row.m.there.length) return;
    if (!was[0]) pick(a, true);
    S.keep[S.keep.has(a) ? "delete" : "add"](a);
  } else if ((go === "right") === (row.side === 0)) pick(a, !was[0]);
  else return;
  if (row.out && go !== "out") for (const [n, i] of row.ids.entries()) { const s = row.clash ? n : row.side; await api("leave-out", { memory: i, from: S.pair[s], into: S.pair[1 - s], on: false }); }
  await refresh();
}

/* ---------- moving with the keyboard ---------- */
const rowsNow = () => [...main.querySelectorAll("[data-row]")].filter((r) => r.offsetParent);
const near = (key) => { const rs = rowsNow(), i = rs.findIndex((r) => r.dataset.row === key); return (rs[i + 1] ?? rs[i - 1])?.dataset.row ?? null; };

function move(step) {
  const rs = rowsNow();
  if (!rs.length) return;
  const here = rs.findIndex((r) => r.contains(document.activeElement)), at = here >= 0 ? here : rs.findIndex((r) => r.tabIndex === 0) - (document.activeElement === document.body ? step : 0);
  const to = rs[Math.max(0, Math.min(rs.length - 1, at + step))];
  rs.forEach((r) => (r.tabIndex = r === to ? 0 : -1));
  S.cur = to.dataset.row;
  to.focus({ preventScroll: true });
  to.scrollIntoView({ block: "nearest" });
}

document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey || dialog.open || !S.data) return;
  const typing = e.target.closest("input, select, textarea");
  if (typing) { if (e.key === "Escape" && e.target.id === "search") { e.target.value = ""; $("#tree").innerHTML = treeView(); e.target.blur(); } return; }
  const views = { 1: "map", 2: "review", 3: "bisect", 4: "history" }, k = e.key.length === 1 ? e.key.toLowerCase() : e.key, on = main.contains(e.target) && e.target.closest("[data-row]");
  const go = S.view === "review" && S.diff && { ArrowLeft: "left", ArrowRight: "right", b: "both", x: "out" }[k];
  let run;
  if (views[k]) run = () => show(views[k]);
  else if (k === "/") run = () => { document.body.classList.add("menu"); $("#search").focus(); };
  else if (k === "?") run = acts["open-keys"];
  else if (k === "ArrowDown" || k === "j") run = () => move(1);
  else if (k === "ArrowUp" || k === "k") run = () => move(-1);
  else if (k === "p" && S.diff?.updates.length) run = acts["preview-bring"];
  else if (go && on) run = () => decide(reviewRows().find((r) => r.key === on.dataset.row), go);
  else if (k === "Enter" && on === e.target) run = () => $("[data-act=peek], [data-act=source], [data-act=read]", on)?.click();
  if (!run || (k.startsWith("Arrow") && !rowsNow().length)) return;
  e.preventDefault();
  S.animate = false;
  guard(async () => run());
});

async function show(view) {
  Object.assign(S, { view, asked: [], opened: null });
  if (S.data.conversations.length) await refresh();
  window.scrollTo(0, 0);
}

/* ---------- dialogs ---------- */
function open(title, body, footer = "", ink = "ctx") {
  dialog.className = ink;
  dialog.innerHTML = `<header><h2 id="dialog-title">${esc(title)}</h2><button class="text" data-act="close">Close</button></header><div class="body" tabindex="-1">${body}</div>${footer ? `<footer>${footer}</footer>` : ""}`;
  if (!dialog.open) dialog.showModal();
}

const said = (c, m) => ({ user: "You", assistant: esc(c.source), document: "Document", update: "Approved update" })[m.role];
const marked = (t, quote) => { const i = quote ? t.indexOf(quote) : -1; return i < 0 ? esc(t) : esc(t.slice(0, i)) + `<mark>${esc(quote)}</mark>` + esc(t.slice(i + quote.length)); };

async function openChat(id, msg, quote) {
  const c = conv(id);
  if (!c) return toast("That chat is not here any more. Its quotes were kept.");
  const { messages } = await api("conversation?id=" + encodeURIComponent(id));
  if (msg && !messages.some((m) => m.id === msg)) toast("That message is not in this chat any more. The quote was kept.");
  open(c.title, messages.map((m, i) => `<article class="msg ${m.role}" id="m${m.id}"><div><span>${m.seq}. ${said(c, m)}</span>${m.role === "update" && i === messages.length - 1 ? `<button class="text" data-act="undo-bring" data-id="${id}" data-msg="${m.id}">Undo this update</button>` : ""}<button class="text" data-act="open-branch" data-id="${id}" data-msg="${m.id}" data-seq="${m.seq}">Branch from here</button></div><p>${m.id === msg ? marked(m.text, quote) : esc(m.text)}</p></article>`).join(""),
    `<button class="text" data-act="open-delete" data-id="${id}">Delete chat</button><button class="text" data-act="open-organise" data-id="${id}">Rename or move</button>${S.data.reader ? `<button class="text" data-act="ask-model" data-id="${id}">Read with ${esc(S.data.reader.name)}</button>` : ""}${c.session ? "" : `<button class="line" data-act="open-message" data-id="${id}">Add a message</button>`}`, inkFor(id));
  const el = msg && document.getElementById("m" + msg);
  if (el) el.scrollIntoView({ block: "center" }); else $(".body", dialog).scrollTop = 0;
}

const form = (act, fields, button, data = "") => [`<form id="f" data-submit="${act}" ${data}>${fields}</form>`, `<button class="fill" form="f">${button}</button>`];
const input = (name, label, value = "", more = "required") => `<label class="field"><span>${label}</span><input name="${name}" value="${esc(value)}" maxlength="200" ${more}></label>`;
const formats = (now, list, attrs) => `<div class="bar">${list.map(([f, l]) => `<button class="${f === now ? "fill" : "line"}" aria-pressed="${f === now}" ${attrs(f)}>${l}</button>`).join("")}</div>`;
const copyFoot = (text, format, name) => `<p>About ${plural(Math.ceil(text.length / 4), "token")}</p><button class="line" data-act="download" data-format="${format}" data-name="${esc(name)}">Download</button><button class="fill" data-act="copy">Copy</button>`;

async function showExport(id, format = "markdown") {
  const { text } = await api(`export?commit=${encodeURIComponent(id)}&format=${format}`);
  open("Export context", `${formats(format, [["markdown", "With quotes"], ["short", "Short"], ["claude", "Claude"], ["json", "JSON"]], (f) => `data-act="open-export" data-id="${id}" data-format="${f}"`)}<pre id="package">${esc(text)}</pre>`, copyFoot(text, format, "context"));
}

async function showHandoff(id, format = "markdown") {
  if (!S.data.conversations.length) throw new Error("Add a chat first.");
  id ??= S.view === "review" ? S.pair[0] : S.chat;
  const { text } = await api(`handoff?${format === "project" ? "project=" + encodeURIComponent(conv(id).project ?? "") : "id=" + encodeURIComponent(id)}&format=${format}`);
  const why = { markdown: "What this chat has decided, with quotes. Paste it into any new chat.", short: "The same without quotes, only references.", claude: "Tagged for Claude, with quotes.", json: "Decisions, sources and history for other programs. The messages themselves are not included.",
    project: "Every chat of this project with its full text, branches and merges. Import the file on another computer to carry on there." }[format];
  open("Export", `<label class="field"><span>Chat</span><select id="handoff" data-format="${format}">${options(id)}</select></label>${formats(format, [["markdown", "Markdown"], ["short", "Short"], ["claude", "Claude"], ["json", "JSON"], ["project", "Whole project"]], (f) => `data-act="open-handoff" data-id="${id}" data-format="${f}"`)}<p class="summary">${why}</p><pre id="package">${esc(text)}</pre>`,
    copyFoot(text, format, format === "project" ? conv(id).project ?? "project" : conv(id).title), inkFor(id));
}

const readerNote = () => `<p class="summary">${esc(S.data.reader.note)} The offline reader sends nothing.</p>`;

/* ---------- sessions from Claude Code and Codex ---------- */
function sessionList(find = "") {
  const want = find.toLowerCase().split(/\s+/), hits = S.found.filter((s) => want.every((w) => `${s.title} ${s.project} ${s.tool}`.toLowerCase().includes(w)));
  return hits.map((s) => {
    const kin = S.found.filter((x) => x.family === s.family && x.id !== s.id);
    return `<li class="mem"><input type="checkbox" id="s${s.id}" name="session" value="${s.id}" ${s.imported || S.wanted.has(s.id) ? "checked" : ""} ${s.imported ? "disabled" : ""}><div><label for="s${s.id}">${esc(s.title)}</label>
      <p class="meta">${s.tool}, ${esc(s.project)}, ${ago(s.updated)}${s.imported ? ", already added" : ""}${kin.some((x) => !x.imported) ? `. <button type="button" class="text" data-act="pick-kin" data-family="${s.family}">Pick all ${kin.length + 1} branches of this chat</button>` : ""}</p></div></li>`;
  }).join("") || `<li class="quiet">No session matches that.</li>`;
}

async function catchUp(quiet) {
  if (!S.data?.conversations.some((c) => c.session)) return;
  const { new: n } = await api("refresh", {});
  if (n) await load();
  if (n || !quiet) toast(n ? `${plural(n, "new message")} read.` : "Nothing new since the last check.");
  return n;
}

function connectView() {
  const c = S.data.connected;
  open("Connect your tools", `<p class="summary">Once a tool is connected, an update you approve here reaches the open session together with your next message. ContextForge never edits a session file.</p>
    ${Object.keys(c).map((t) => `<h3>${t}</h3>${c[t].plugin ? `<p class="summary">Connected through the ContextForge plugin. You can also type <code>${t === "Codex" ? "$contextforge:merge" : "/merge"}</code> there.</p>` : `<p>${c[t].on ? "Connected." : "Not connected."} ${c[t].on ? "Disconnecting removes the hook from" : "Connecting adds one hook to"} <code>${esc(c[t].file)}</code>${c[t].on ? "." : ". If that file exists, a copy is saved next to it first."}${t === "Codex" ? " Codex then asks you to trust the hook: open <code>/hooks</code> in Codex once." : ""}</p>
      <div class="bar"><button class="${c[t].on ? "line" : "fill"}" data-act="connect" data-tool="${t}" ${c[t].on ? "" : "data-on"}>${c[t].on ? "Disconnect" : "Connect"} ${t}</button></div>`}`).join("")}`,
    `<button class="fill" data-act="close">Done</button>`);
}

/* ---------- the tour ---------- */
const named = (t) => S.data.conversations.find((c) => c.title === t && c.project === "Library seats (demo)");
const picked = (words) => S.diff?.sides.flat().some((m) => m.text.includes(words) && S.picks.has(m.id));
const TOUR = [
  { text: "This project plans an app that shows free library seats. Two ideas went into their own branches. Choose “Review against Seat finder” next to QR codes.", at: "reviewQR codes",
    done: () => S.diff && S.pair[0] === named("Seat finder")?.id && S.pair[1] === named("QR codes")?.id },
  { text: "Both chats decided how long a seat stays taken: 20 minutes and 90 minutes. Pick one with the arrows between them, or press ← or →. The unused side is struck out.", at: "clash", done: () => picked("seat marked as taken") },
  { text: "Now bring over the February launch. Its reason is the QR codes, which Seat finder has never heard of. ContextForge says so. Choose “Bring it too”.", at: "launch", done: () => picked("in February") && picked("printed QR code") },
  { text: "Open the preview (P). It shows the plan before and after, and the exact message Seat finder will get. Then merge.", at: "preview", done: () => S.data.history.some((e) => e.kind === "merge" && !e.undone && e.into_id === named("Seat finder")?.id) },
  { text: "Done. The merge is in the history with its quotes, and you can undo it there. The map shows it as a line from QR codes back into Seat finder.", end: true },
];

function coach() {
  const el = $("#coach");
  if (S.tour !== null && !named("Seat finder")) S.tour = null;
  while (S.tour !== null && !TOUR[S.tour].end && TOUR[S.tour].done()) S.tour++;
  document.querySelectorAll(".pointed").forEach((x) => x.classList.remove("pointed"));
  if (S.tour === null) return void (el.innerHTML = "");
  const t = TOUR[S.tour], lost = !t.end && (S.tour ? S.view !== "review" || !S.diff : S.view !== "map");
  const text = lost ? (S.tour ? "The tour carries on in Review, with Seat finder and QR codes." : "The tour starts on the map.") : t.text;
  if (el.dataset.now !== text || !el.innerHTML) {
    el.dataset.now = text;
    el.innerHTML = `<p><b>${S.tour + 1} of ${TOUR.length}</b> ${esc(text)}</p>${lost ? `<button data-act="tour-back">Go there</button>` : ""}${t.end ? `<button data-act="show" data-to="map">Show the map</button><button data-act="open-import">Add my own chats</button><button data-act="tour-clear">Remove the demo</button>` : ""}<button data-act="tour-end">${t.end ? "Close" : "End the tour"}</button>`;
  }
  const row = (w) => [...main.querySelectorAll(".row")].find((r) => r.textContent.includes(w));
  const target = lost ? null : t.at === "clash" ? row("seat marked as taken") : t.at === "launch" ? row("in February") : t.at && main.querySelector(`[data-tour="${t.at}"]`);
  target?.classList.add("pointed");
}

/* ---------- actions ---------- */
const reset = () => { for (const k of ["picks", "keep", "settled"]) S[k].clear(); S.choices = {}; S.cur = S.opened = null; };
const acts = {
  menu: (d, b) => b.setAttribute("aria-expanded", document.body.classList.toggle("menu")),
  show: (d) => show(d.to),
  tour: async () => { reset(); S.pair = [null, null]; S.chat = null; S.project = "Library seats (demo)"; await api("demo", { name: "project" }); S.tour = 0; S.view = "map"; S.apart = false; await load(); },
  "tour-back": async () => { if (S.tour) { S.pair = [named("Seat finder").id, named("QR codes").id]; S.apart = false; S.view = "review"; } else { S.project = "Library seats (demo)"; S.view = "map"; } await refresh(); },
  "tour-end": () => { S.tour = null; coach(); },
  "tour-clear": async () => { S.tour = null; await api("delete-project", { project: "Library seats (demo)" }); reset(); S.view = "map"; await load(); toast("Demo removed."); },
  project: async (d) => { S.project = d.project || null; S.view = "map"; S.cur = null; document.body.classList.remove("menu"); await refresh(); window.scrollTo(0, 0); },
  chat: async (d) => {
    const c = conv(d.id), up = conv(c.forked_from), kid = S.data.conversations.filter((x) => x.forked_from === c.id).at(-1);
    const next = up ? [up.id, c.id] : [c.id, kid?.id ?? S.pair.find((p) => p && p !== c.id) ?? null];
    if (next.join() !== S.pair.join()) { reset(); S.pair = next; S.apart = false; }
    Object.assign(S, { chat: c.id, project: c.project, asked: [] });
    document.body.classList.remove("menu");
    if (S.view === "history") S.view = "map";
    await refresh();
    if (S.view === "map") main.querySelector(`[data-row="${c.id}"]`)?.scrollIntoView({ block: "center" });
  },
  review: async (d) => { reset(); S.pair = [d.a, d.b]; S.chat = d.a; S.apart = false; await show("review"); },
  swap: async () => { S.pair.reverse(); S.opened = null; await refresh(); },
  unfold: (d) => { S.unfolded.add(d.id); render(); },
  peek: async (d) => {
    S.cur = d.rowKey;
    if (S.opened === d.rowKey && S.peeked === d.mem) S.opened = null;
    else {
      const m = mem(d.mem), c = conv(m.conversation_id), { messages } = c ? await api("conversation?id=" + encodeURIComponent(c.id)) : { messages: [] };
      const i = messages.findIndex((x) => x.id === m.message_id), one = (x, q) => `<div class="msg ${x.role}"><div><span>${x.seq}. ${said(c, x)}</span></div><p>${q ? marked(x.text, q) : esc(short(x.text, 220))}</p></div>`;
      S.source = i < 0 ? `<p>The chat this came from is not here any more. These words were kept: “${esc(m.quote)}”</p>`
        : `${messages[i - 1] ? one(messages[i - 1]) : ""}${one(messages[i], m.quote)}<p class="aside"><button class="text" data-act="source" data-id="${c.id}" data-msg="${m.message_id}" data-quote="${esc(m.quote)}">Open the whole chat</button>${m.was.length ? `<button class="text" data-act="trace" data-id="${S.pair[S.diff.sides[0].some((x) => x.id === m.id) ? 0 : 1]}" data-mem="${m.id}">See how it changed</button>` : ""}</p>`;
      S.opened = d.rowKey; S.peeked = d.mem;
    }
    render();
  },
  "bring-too": async (d) => { // everything it leans on, however long the chain
    const add = (id) => { for (const r of mem(id).relies) if (!S.picks.has(r.id)) { pick(r.id, true); add(r.id); } };
    add(d.mem); await refresh();
  },
  "bring-clear": async (d) => { for (const r of reviewRows()) if (!r.clash && !r.out && r.side === +d.side && !r.m.unsure) S.picks.add(r.m.id); await refresh(); },
  "undo-out": () => decide({ ...S.lastOut, out: true }, "out"),
  "put-back": async (d) => { await api("leave-out", { memory: d.mem, from: d.from, into: d.into, on: false }); await load(); },
  "open-keys": () => open("Keys", `<table class="keylist">${[["↑ ↓ or J K", "Move through the list"], ["← →", "Bring the decision to the left or right chat"], ["B", "Keep both"], ["X", "Leave it out, or put it back"], ["Enter", "Show the source of the decision"], ["P", "Preview the merge"], ["1 2 3 4", "Map, Review, Bisect, History"], ["/", "Search chats and decisions"], ["Esc", "Close"]].map(([k, t]) => `<tr><th>${k.split(" ").map((x) => (x === "or" ? "or" : `<kbd>${x}</kbd>`)).join(" ")}</th><td>${t}</td></tr>`).join("")}</table>`, `<button class="text" data-act="tour-again">Take the tour</button><button class="fill" data-act="close">Done</button>`),
  "tour-again": async () => { dialog.close(); await acts.tour(); },
  "open-organise": (d) => { const c = conv(d.id); open("Rename or move", ...form("organise", `${input("title", "Name", c.title)}<label class="field"><span>Project</span><input name="project" value="${esc(c.project ?? "")}" maxlength="100" list="projects"><datalist id="projects">${[...new Set(S.data.conversations.map((x) => x.project).filter(Boolean))].map((p) => `<option value="${esc(p)}">`).join("")}</datalist></label><p class="quiet">Moving a chat takes all of its branches along.</p>`, "Save", `data-id="${d.id}"`)); },
  "open-import": async () => {
    S.found = (await api("sessions")).sessions;
    S.wanted = new Set();
    if (!S.found.length) return acts["open-file"]();
    open("Add chats", `<form id="f" data-submit="sessions"><p class="summary">These are the Claude Code and Codex sessions on this computer. ContextForge reads the ones you pick, changes nothing in them, and sends nothing anywhere.</p>
      <label class="field"><span>Search by title, project or tool</span><input type="search" id="find" autocomplete="off"></label><ul id="found">${sessionList()}</ul></form>`,
      `<button class="text" data-act="open-file">Use a file or pasted text</button><button class="text" data-act="open-connect">Connect your tools</button><button class="fill" form="f">Add chats</button>`);
  },
  "pick-kin": (d) => {
    for (const s of S.found) if (s.family === d.family && !s.imported) S.wanted.add(s.id);
    $("#found").innerHTML = sessionList($("#find").value);
  },
  refresh: () => catchUp(false),
  "open-connect": connectView,
  connect: async (d) => { await api("connect", { tool: d.tool, on: "on" in d }); S.data = await api("state"); render(); connectView(); },
  close: () => dialog.close(),
  demo: async (d) => { const { ids } = await api("demo", { name: d.name }); S.pair = ids; S.view = "review"; await load(); },
  "open-file": () => open("Import a chat", ...form("import", `<p class="summary">Use a Claude or ChatGPT data export (conversations.json), a file from Gemini CLI’s <code>/chat share</code>, a ContextForge project file, a Markdown handoff, or pasted text with “User:” and “Assistant:” lines. It stays on this computer.</p>
    <label class="field"><span>Choose a file</span><input type="file" name="file" accept=".json,.md,.txt"></label><label class="field"><span>Or paste the chat</span><textarea name="text"></textarea></label><label class="field"><span>Name for pasted text</span><input name="name" maxlength="200"></label>`, "Import")),
  read: (d) => openChat(d.id),
  source: (d) => openChat(d.id, d.msg, d.quote),
  "open-branch": (d) => open("Branch the chat", ...form("branch", `<p class="summary">The branch keeps messages 1 to ${esc(d.seq)}. The original chat does not change.</p>${input("title", "Name this branch", d.title)}`, "Create branch", `data-id="${d.id}" data-msg="${d.msg}" data-next="${d.next ?? "map"}"`)),
  "open-message": (d) => open("Add a message", ...form("message", `<p class="summary">Continue in Claude or ChatGPT, then paste the new messages here.</p><label class="field"><span>Written by</span><select name="role"><option value="user">You</option><option value="assistant">The AI</option></select></label><label class="field"><span>Message</span><textarea name="text" required></textarea></label>`, "Add message", `data-id="${d.id}"`)),
  "open-delete": (d) => open("Delete this chat?", `<p>“${esc(conv(d.id).title)}” is removed for good. Quotes already merged or brought to another chat stay there.</p>`, `<button class="line" data-act="close">Keep it</button><button class="fill" data-act="delete" data-id="${d.id}">Delete chat</button>`),
  delete: async (d) => { await api("delete", { conversation: d.id }); dialog.close(); await load(); toast("Chat deleted."); },
  "ask-model": (d) => { const n = esc(S.data.reader.name); open(`Read with ${n}`, `<p>${n} reads “${esc(conv(d.id).title)}” and replaces its decisions and summary. A decision is dropped if its quote is not word for word in the chat, and stays marked if you never agreed to it.</p>${readerNote()}`, `<button class="line" data-act="close">Cancel</button><button class="fill" data-act="model" data-id="${d.id}">Send to ${n}</button>`); },
  model: async (d, b) => {
    b.disabled = true; b.textContent = `${S.data.reader.name} is reading`;
    const r = await api("read", { conversation: d.id, reader: "model" });
    dialog.close(); await load();
    toast(r.dropped ? `Done. ${plural(r.dropped, "decision")} dropped for lacking an exact quote.` : "Done. Every decision has an exact quote.");
  },
  "ask-cross": () => { const n = esc(S.data.reader.name); open("Look for more contradictions", `<p>${n} compares the decisions of both chats and flags clashes the offline rules cannot see. You still settle each one.</p>${readerNote()}`, `<button class="line" data-act="close">Cancel</button><button class="fill" data-act="cross">Send to ${n}</button>`); },
  cross: async (d, b) => {
    b.disabled = true; b.textContent = `${S.data.reader.name} is comparing`;
    const r = await api("crosscheck", { a: S.pair[0], b: S.pair[1] });
    dialog.close(); await refresh();
    toast(`${S.data.reader.name} flagged ${plural(r.found, "contradiction")}. ${S.diff ? "New ones appear under Decided differently." : "They appear when you tick either side."}`);
  },
  apart: async () => { S.apart = !S.apart; reset(); await refresh(); },
  "preview-bring": async () => {
    if (await catchUp(true)) return toast("New messages came in. Look over your picks, then preview again.");
    S.approving = { a: S.pair[0], b: S.pair[1], picks: [...S.picks], keep: [...S.keep], settled: [...S.settled], hash: S.diff.hash };
    const n = S.diff.updates.reduce((s, u) => s + u.items.length, 0);
    open("Preview the merge", S.diff.updates.map((u) => `<section class="upd ${inkFor(u.into)}"><h3>${esc(u.into_title)} after the merge</h3>${planDiff(u)}
      ${u.items.filter((i) => i.unsure || i.missing.length).map((i) => `<p class="flag">${esc(short(i.memory.text, 90))} ${i.unsure ? UNSURE[i.unsure] + "." : ""} ${i.missing.map((t) => `It relies on “${esc(short(t, 80))}”, which stays out.`).join(" ")}</p>`).join("")}
      <h4>The message it gets, word for word</h4><pre>${esc(u.text)}</pre></section>`).join(""),
      `<button class="line" data-act="close">Keep editing</button><button class="fill" data-act="bring">Merge ${plural(n, "decision")}</button>`);
  },
  bring: async (d, b) => {
    b.disabled = true;
    let done;
    try { ({ done } = await api("bring", S.approving)); } catch (e) { dialog.close(); await load(); throw e; }
    S.done = done; reset();
    await load();
    const live = (u) => { const c = conv(u.conversation); return c.session && S.data.connected[c.source]?.on; }, off = done.map((u) => conv(u.conversation)).find((c) => c.session && !S.data.connected[c.source]?.on);
    open(done.length > 1 ? "Both chats updated" : `${done[0].title} updated`, `<p class="summary">${done.every(live) ? "Nothing to paste. Your next message in the live session carries the update with it, and you can undo it until then." : `ContextForge has the update. ${done.some(live) ? "One live chat gets it with your next message there. The other" : "The live chat"} does not have it yet, so paste it there before you continue${off ? `, or <button class="text" data-act="open-connect">connect ${esc(off.source)}</button> to have it delivered` : ""}.`}</p>${done.map((u, i) => `<h3>${esc(u.title)}</h3><pre id="note${i}">${esc(u.text)}</pre>`).join("")}`,
      `<button class="text" data-act="undo-bring">Undo</button>${done.map((u, i) => live(u) ? "" : `<button class="line" data-act="copy" data-from="note${i}">Copy for ${esc(short(u.title, 28))}</button>`).join("")}<button class="fill" data-act="close">Done</button>`);
  },
  "undo-bring": async (d) => { await api("undo-updates", { done: d.id ? [{ conversation: d.id, message: d.msg }] : S.done }); dialog.close(); await load(); toast("Update undone. The history keeps a record."); },
  preview: () => {
    const p = S.prev;
    S.approving = { context: S.ctx, conversations: pair(), picks: [...S.picks], choices: { ...S.choices }, hash: p.hash };
    open("Preview the merge", `<p class="summary">This is the whole context after the merge, word for word.</p><pre>${esc(p.text)}</pre>`,
      `<p>About ${plural(p.tokens, "token")}. The full chats are about ${p.source_tokens.toLocaleString("en")}.</p><button class="line" data-act="close">Keep editing</button><button class="fill" data-act="approve">Approve and merge</button>`);
  },
  approve: async (d, b) => {
    b.disabled = true;
    const before = head().id;
    try { await api("merge", S.approving); } catch (e) { dialog.close(); await load(); throw e; }
    S.undo = before; reset();
    dialog.close(); await load(); toast("Merged.", "undo", "Undo");
  },
  undo: async () => { await api("rollback", { commit: S.undo }); await load(); toast("Merge undone. It stays in the history."); },
  rollback: async (d) => { await api("rollback", { commit: d.id }); dialog.close(); await load(); toast("Rolled back. Later versions stay in the history."); },
  commit: async (d) => {
    const c = S.data.contexts.find((x) => x.commits.some((k) => k.id === d.id)), k = c.commits.find((k) => k.id === d.id);
    const { text } = await api(`export?commit=${encodeURIComponent(d.id)}&format=markdown`);
    open(k.label, k.state.length ? `<pre>${esc(text)}</pre>` : "<p>This version is empty.</p>", (c.commits.at(-1).id === d.id ? "" : `<button class="line" data-act="rollback" data-id="${d.id}">Roll back to this</button>`) + `<button class="fill" data-act="open-export" data-id="${d.id}">Export</button>`);
  },
  "open-export": (d) => showExport(d.id, d.format),
  "open-handoff": (d) => showHandoff(d.id, d.format),
  copy: async (d) => { await navigator.clipboard.writeText($("#" + (d.from ?? "package")).textContent); toast("Copied."); if (dialog.open) $(`[data-act=copy]${d.from ? `[data-from=${d.from}]` : ""}`, dialog).textContent = "Copied"; },
  download: (d) => {
    const a = document.createElement("a"), ext = { markdown: "md", short: "md", claude: "xml", json: "json", project: "contextforge.json" }[d.format];
    a.href = URL.createObjectURL(new Blob([$("#package").textContent], { type: "text/plain" }));
    a.download = `${d.name.replace(/[^\p{L}\p{N}]+/gu, "-").replace(/^-|-$/g, "").slice(0, 60) || "context"}.${ext}`; a.click(); URL.revokeObjectURL(a.href);
  },
  trace: async (d) => {
    Object.assign(S, { view: "bisect", chat: d.id, asked: [] });
    await refresh();
    const el = document.getElementById("t" + d.mem);
    el?.scrollIntoView({ block: "center" }); el?.focus({ preventScroll: true });
  },
  "bisect-start": async () => { S.asked = [{ good: 0, bad: S.bis.steps.length }]; await refresh(); window.scrollTo(0, 0); },
  "bisect-answer": async (d) => {
    const { good, bad, mid } = S.bis;
    S.asked.push(d.right ? { good: mid, bad } : { good, bad: mid });
    try { await refresh(); } catch (e) { await load(); throw e; }
    if (S.bis.found) $("h2", main).focus();
  },
  "bisect-back": async () => { S.asked.pop(); await refresh(); },
  "open-checkpoint": () => open("Save a checkpoint", ...form("checkpoint", input("label", "Name this checkpoint"), "Save checkpoint")),
  "open-context": () => open("New context", ...form("context", input("title", "Name this context"), "Create context")),
};

const submits = {
  sessions: async () => {
    if (!S.wanted.size) throw new Error("Pick at least one session.");
    const r = await api("import-sessions", { ids: [...S.wanted] });
    reset(); S.pair = [null, null]; S.apart = false; S.view = "map"; S.tour = null;
    S.data = await api("state"); S.project = conv(r.ids[0])?.project ?? null; S.chat = r.ids[0];
    toast(`Added ${plural(r.ids.length, "chat")}.${r.gaps ? " The start of one was no longer on this computer, so it begins later." : ""}`);
  },
  import: async (f) => {
    const file = f.file.files[0], text = file ? await file.text() : f.text.value;
    const { ids, missing } = await api("import", { name: file ? file.name : f.name.value || "Pasted chat", text });
    reset(); S.pair = [null, null]; S.data = await api("state"); S.project = conv(ids[0])?.project ?? null; S.chat = ids[0]; S.view = "map";
    toast(`Imported ${plural(ids.length, "chat")}.${missing ? ` ${plural(missing, "quote")} could not be checked, because the chat behind ${missing === 1 ? "it" : "them"} is not in the file.` : ""}`);
  },
  organise: async (f) => { const c = conv(f.dataset.id), title = f.title.value; await api("organise", { conversation: c.id, project: f.project.value, ...(title === c.title ? {} : { title }) }); S.project = f.project.value.trim() || null; },
  branch: async (f) => {
    const { id } = await api("branch", { conversation: f.dataset.id, message: f.dataset.msg, title: f.title.value });
    const review = f.dataset.next === "review";
    reset(); S.pair = [f.dataset.id, id]; S.view = f.dataset.next; S.apart = false; S.asked = [];
    toast(review ? "Branch created. Bring over the decisions you still want in it." : "Branch created. Add messages to take it further.");
  },
  message: async (f) => { await api("message", { conversation: f.dataset.id, role: f.role.value, text: f.text.value }); toast("Message added."); },
  checkpoint: async (f) => { await api("checkpoint", { context: S.ctx, label: f.label.value }); toast("Checkpoint saved."); },
  context: async (f) => { S.ctx = (await api("context", { title: f.title.value })).id; toast("Context created."); },
};

const guard = async (fn) => {
  document.body.setAttribute("aria-busy", "true");
  try { await fn(); } catch (e) {
    // A modal dialog covers the toast, so errors appear inside it when one is open.
    const foot = dialog.open && $("footer", dialog);
    if (foot) {
      $("[role=alert]", foot)?.remove();
      foot.insertAdjacentHTML("afterbegin", `<p role="alert">${esc(e.message)}</p>`);
      foot.querySelectorAll("button:disabled").forEach((b) => { b.disabled = false; b.textContent = "Try again"; });
    } else toast(e.message === "Failed to fetch" ? "ContextForge is not running any more. Start it again in the terminal, then reload this page." : e.message);
  } finally { document.body.removeAttribute("aria-busy"); }
};

document.addEventListener("click", (e) => {
  const at = (s) => e.target.closest(s), v = at("[data-view]"), a = at("[data-act]"), c = at("[data-choose]"), go = at("[data-go]"), row = at("[data-row]");
  if (v) guard(() => S.data && show(v.dataset.view));
  else if (a) guard(() => acts[a.dataset.act](a.dataset, a));
  else if (go) { S.animate = e.detail > 0; const r = reviewRows().find((r) => r.key === row.dataset.row); guard(() => decide(r, go.dataset.go)); }
  else if (c) {
    const { key, choose } = c.dataset;
    if (S.choices[key] === choose) delete S.choices[key]; else S.choices[key] = choose;
    S.animate = e.detail > 0;
    guard(refresh);
  } else if (e.target === dialog) dialog.close();
  else if (row && !getSelection().toString()) { rowsNow().forEach((r) => (r.tabIndex = r === row ? 0 : -1)); S.cur = row.dataset.row; row.focus({ preventScroll: true }); }
});
document.addEventListener("toggle", (e) => { if (e.target.dataset?.fold) S.unfolded[e.target.open ? "add" : "delete"](e.target.dataset.fold); }, true);
let pointer = false; // keyboard picks appear at once, pointer picks slide in
document.addEventListener("pointerdown", () => (pointer = true), true);
document.addEventListener("keydown", () => (pointer = false), true);
document.addEventListener("change", (e) => {
  const t = e.target, d = t.dataset;
  if (t.name === "session") return void S.wanted[t.checked ? "add" : "delete"](t.value);
  if (t.id === "handoff") return guard(() => showHandoff(t.value, d.format));
  if (d.mem) pick(d.mem, t.checked);
  else if (d.topic !== undefined) for (const m of conv(S.pair[d.side]).memories) { if (m.topic === d.topic && !S.prev.inside.includes(m.id) && (!t.checked || !["ai", "implied"].includes(m.unsure))) pick(m.id, t.checked); } // what nobody confirmed is ticked by hand
  else if (d.side !== undefined) { S.pair[d.side] = t.value; S.chat = S.pair[0]; S.project = conv(t.value).project; reset(); return guard(load); }
  else if (t.id === "chat") { S.chat = t.value; S.asked = []; }
  else if (t.id === "ctx") { S.ctx = t.value; S.choices = {}; }
  else return;
  S.animate = pointer;
  guard(refresh);
});
document.addEventListener("input", (e) => {
  if (e.target.id === "find") $("#found").innerHTML = sessionList(e.target.value);
  if (e.target.id === "search" && S.data) $("#tree").innerHTML = treeView();
});
let checked = 0; // coming back from a terminal picks up what was said there
document.addEventListener("visibilitychange", () => {
  if (document.hidden || dialog.open || S.asked.length || Date.now() - checked < 5000) return;
  checked = Date.now();
  guard(() => catchUp(true));
});
document.addEventListener("submit", (e) => {
  e.preventDefault();
  guard(async () => { await submits[e.target.dataset.submit](e.target); dialog.close(); await load(); });
});

guard(async () => {
  await load();
  if (new URLSearchParams(location.search).has("tour") && named("Seat finder")) { S.tour = 0; S.project = "Library seats (demo)"; history.replaceState(null, "", "/"); await refresh(); }
});
