"use strict";
// All merge decisions happen on the server; this file only shows them and sends choices.
const $ = (s, el = document) => el.querySelector(s);
const main = $("#main"), dialog = $("#dialog"), toastEl = $("#toast");
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const plural = (n, one, many = one + "s") => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;
const KIND = { decision: "Decision", constraint: "Constraint", fact: "Fact", rejected: "Rejected", question: "Open question" };
const INK = ["a", "b"];

const S = { view: "merge", data: null, ctx: null, pair: [null, null], picks: new Set(), choices: {}, prev: null, diff: null, keep: new Set(), apart: false, chat: null, bis: null, asked: [], shown: new Set(), animate: false };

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

const conv = (id) => S.data.conversations.find((c) => c.id === id);
const context = () => S.data.contexts.find((c) => c.id === S.ctx);
const head = () => context().commits.at(-1);
const pair = () => S.pair.filter(Boolean);
// Chats that share their first message are branches of one conversation.
const related = () => pair().length === 2 && conv(S.pair[0]).path[0].id === conv(S.pair[1]).path[0].id;
const branching = () => related() && !S.apart;
const inkOf = (sources) => {
  const k = new Set(sources.map((s) => S.pair.indexOf(s.conversation)));
  if (k.has(0) && k.has(1)) return "both";
  return k.has(0) ? "a" : k.has(1) ? "b" : "ctx";
};

async function load() {
  S.data = await api("state");
  const ids = S.data.conversations.map((c) => c.id);
  S.pair = S.pair.map((id) => (ids.includes(id) ? id : null));
  S.asked = []; // the chats may have changed, so an unfinished search starts over
  for (const i of [0, 1]) S.pair[i] ??= ids.find((id) => !S.pair.includes(id)) ?? null;
  if (!ids.includes(S.chat)) S.chat = S.pair[0];
  if (!S.data.contexts.some((c) => c.id === S.ctx)) S.ctx = S.data.contexts.at(-1)?.id ?? null;
  if (ids.length && !S.ctx) { S.ctx = (await api("context", { title: "Merged context" })).id; S.data = await api("state"); }
  const known = new Set(pair().flatMap((id) => conv(id).memories.map((m) => m.id)));
  S.picks = new Set([...S.picks].filter((p) => known.has(p)));
  S.keep = new Set([...S.keep].filter((p) => S.picks.has(p)));
  await refresh();
}

let turn = 0;
async function refresh() {
  const mine = ++turn;
  const diff = branching() ? await api("branches", { a: S.pair[0], b: S.pair[1], picks: [...S.picks], keep: [...S.keep] }) : null;
  const prev = !diff && S.ctx && pair().length ? await api("preview", { context: S.ctx, conversations: pair(), picks: [...S.picks], choices: S.choices }) : null;
  const bis = S.view === "bisect" && S.chat ? await api("bisect", { conversation: S.chat, ...S.asked.at(-1) }) : null;
  if (mine !== turn) return; // a newer click already asked again
  S.bis = bis;
  S.prev = prev;
  S.diff = diff;
  render();
}

function render() {
  const focus = document.activeElement?.dataset?.k;
  document.querySelectorAll("nav button").forEach((b) => (b.dataset.view === S.view ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
  main.innerHTML = !S.data.conversations.length ? emptyView() : { merge: S.diff ? branchView : mergeView, bisect: bisectView, graph: graphView, history: historyView }[S.view]();
  main.querySelectorAll("[data-mixed]").forEach((b) => (b.indeterminate = true));
  if (focus) main.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
}

const emptyView = () => `<section class="empty"><h2><span class="a">Branch a chat.</span><span class="b">Bring back what matters.</span></h2>
  <p>Take one idea into its own branch while the main chat carries on. Then see what each side decided since, and move single decisions either way.</p>
  <div class="bar"><button class="fill" data-act="demo" data-name="branches">Open the branch demo</button><button class="line" data-act="demo" data-name="chats">Merge two separate chats</button><button class="line" data-act="open-import">Add your own chats</button></div></section>`;

/* ---------- merge view ---------- */
function chatColumn(side) {
  const ink = INK[side], c = conv(S.pair[side]);
  if (!c) return `<section class="chat ${ink}"><h2>Add a second chat</h2><p class="summary">Add another conversation, or branch the first one from the graph.</p><button class="line" data-act="open-import">Add a chat</button></section>`;
  const d = S.diff, ms = d ? d.sides[side] : c.memories, topics = new Map();
  const inside = new Set(d ? ms.filter((m) => m.held).map((m) => m.id) : S.prev.inside), shared = new Set(d ? [] : S.prev.shared);
  const note = (m) => (inside.has(m.id) ? (d ? ", in both chats" : ", already merged") : shared.has(m.id) ? ", in both chats" : "") + (m.via ? `, brought from ${esc(m.via)}` : "");
  for (const m of ms) topics.set(m.topic, [...(topics.get(m.topic) ?? []), m]);
  return `<section class="chat ${ink}" aria-label="Chat ${ink.toUpperCase()}">
    <div class="pickchat">${S.diff ? "" : `<span class="letter" aria-hidden="true">${ink.toUpperCase()}</span>`}
      <select data-side="${side}" data-k="side${side}" aria-label="Chat ${ink.toUpperCase()}">${S.data.conversations.map((x) => `<option value="${x.id}" ${x.id === c.id ? "selected" : ""} ${x.id === S.pair[1 - side] ? "disabled" : ""}>${esc(x.title)}, ${esc(x.source)}</option>`).join("")}</select></div>
    <h2>${esc(c.title)}</h2>
    <p class="summary">${d ? `${ms.length ? plural(ms.length, "memory", "memories") : "Nothing new"} since the branch.` : esc(c.summary)}</p>
    ${c.waiting ? `<p class="summary">${plural(c.waiting, "update")} ${S.data.connected[c.source].on ? `will arrive with your next message in ${esc(c.source)}.` : `not in ${esc(c.source)} yet. <button class="text" data-act="open-connect">Connect ${esc(c.source)}</button>`}</p>` : ""}
    <div class="tools"><button class="text" data-act="read" data-id="${c.id}">Read the chat</button>
      ${c.session ? `<button class="text" data-act="refresh" data-k="refresh${side}">Check for new messages</button>` : ""}
      ${S.data.haiku ? `<button class="text" data-act="ask-haiku" data-id="${c.id}">${c.reader === "haiku" ? "Read again with Haiku" : "Summarise with Haiku"}</button>` : ""}</div>
    ${[...topics].map(([t, ms]) => {
      const free = ms.filter((m) => !inside.has(m.id)), on = free.filter((m) => S.picks.has(m.id)).length;
      return `<div class="topic"><label><input type="checkbox" data-topic="${esc(t)}" data-side="${side}" data-k="${side}t${esc(t)}" ${free.length && on === free.length ? "checked" : ""} ${on && on < free.length ? "data-mixed" : ""} ${free.length ? "" : "disabled"}><span>${esc(t)}</span><span class="quiet">${on} of ${ms.length}</span></label>
        <ul>${ms.map((m) => `<li class="mem"><input type="checkbox" id="${side}${m.id}" data-mem="${m.id}" data-k="${side}m${m.id}" ${S.picks.has(m.id) || inside.has(m.id) ? "checked" : ""} ${inside.has(m.id) ? "disabled" : ""}>
          <div><label for="${side}${m.id}">${esc(m.text)}</label><p class="meta"><b>${KIND[m.kind]}</b>, <button class="text" data-act="source" data-id="${m.conversation_id}" data-msg="${m.message_id}" data-quote="${esc(m.quote)}">message ${m.seq}</button>${note(m)}</p>${(d ? m.was : []).map((t) => `<p class="meta">Before: <s>${esc(t)}</s></p>`).join("")}${d && m.was.length ? `<button class="text meta" data-act="trace" data-id="${c.id}" data-mem="${m.id}">See how it changed</button>` : ""}</div></li>`).join("")}</ul></div>`;
    }).join("") || d && `<p class="quiet">Add the messages you wrote after branching, and new decisions appear here.</p>` || `<p class="quiet">No memories found.${S.data.haiku ? " Haiku may find some the offline reader missed." : ""}</p>`}
  </section>`;
}

const from = (s) => `<button class="text" data-act="source" data-id="${s.conversation}" data-msg="${s.message_id}" data-quote="${esc(s.quote)}">${esc(s.title)}, message ${s.message}</button>`;

const fromMemory = (m) => from({ conversation: m.conversation_id, message_id: m.message_id, quote: m.quote, title: m.title, message: m.seq });

function clashView(c) {
  const side = (key, f, value) => `<button class="side ${inkOf(f.sources)}" data-choose="${key}" data-key="${esc(c.key)}" data-k="${key}${esc(c.key)}" aria-pressed="${c.choice === key}"><strong>${esc(value || f.text)}</strong><span>${esc(f.text)}</span><span class="quiet">${f.inside ? "Already in this context" : esc(f.sources[0].title)}</span></button>`;
  return `<li class="clash ${c.choice ? "settled" : ""} ${c.choice === "both" ? "keepboth" : ""}"><p>${esc(c.reason)}</p>
    <div class="versus">${side("a", c.left, c.a_value)}${side("b", c.right, c.b_value)}</div>
    <button class="text" data-choose="both" data-key="${esc(c.key)}" data-k="both${esc(c.key)}" aria-pressed="${c.choice === "both"}">${c.choice === "both" ? "Keeping both, marked as differing" : "Both can stand"}</button></li>`;
}

function itemView(i) {
  const ink = inkOf(i.sources), fresh = S.animate && !S.shown.has(i.id);
  return `<li class="item ${ink} ${fresh ? "new" : ""}"><p>${esc(i.text)}</p>
    <p class="meta">${KIND[i.kind]}, from ${i.sources.map(from).join(" and ")}</p>
    ${i.set_aside.map((x) => `<p class="meta">Set aside: <s>${esc(x.text)}</s></p>`).join("")}
    ${i.stands_with.map((x) => `<p class="meta">Kept alongside: ${esc(x)}</p>`).join("")}</li>`;
}

function mergeView() {
  const p = S.prev, inside = new Set(head().state.map((i) => i.id)), changed = new Set(p.changed);
  const going = p.items.filter((i) => !inside.has(i.id) || changed.has(i.id)), rest = p.items.filter((i) => inside.has(i.id) && !changed.has(i.id));
  const pending = p.added.length + p.changed.length + p.removed.length;
  const waiting = new Set(p.conflicts.filter((c) => !c.choice).flatMap((c) => [c.a, c.b]));
  const sure = going.filter((i) => !waiting.has(i.id));
  const html = `<div class="bench">${chatColumn(0)}
    <section class="sheet" aria-label="Merged context"><header><h2>${esc(context().title)}</h2></header>
      ${!pending && !rest.length && !p.conflicts.length ? `<p class="lead">Tick a whole topic or single memories in either chat. They collect here, and nothing is saved until you approve it.</p>
        ${S.data.haiku && pair().length === 2 ? `<p><button class="text" data-act="ask-cross">Look for more contradictions with Haiku</button></p>` : ""}` : ""}
      ${p.conflicts.length ? `<div class="block"><h3>${p.open.length ? plural(p.open.length, "contradiction") + " to settle" : "Contradictions settled"}</h3>${p.circular ? `<p>These choices go round in a circle. Change one of them.</p>` : ""}<ul>${p.conflicts.map(clashView).join("")}</ul></div>` : ""}
      ${sure.length ? `<div class="block"><h3>Going in</h3><ul>${sure.map(itemView).join("")}</ul></div>` : ""}
      ${p.removed.length ? `<div class="block"><h3>Coming out</h3><ul>${p.removed.map((t) => `<li class="item"><s>${esc(t)}</s></li>`).join("")}</ul></div>` : ""}
      ${rest.length ? `<div class="block"><h3>Already in this context</h3><ul>${rest.map(itemView).join("")}</ul></div>` : ""}
      ${related() ? `<p class="summary"><button class="text" data-act="apart" data-k="apart">Compare as branches instead</button></p>` : ""}
      <div class="dock"><p>${dockText(p, pending)}</p>${pending || p.open.length ? `<button class="fill" data-act="preview" data-k="preview" ${p.open.length || p.circular ? "disabled" : ""}>Preview the merge</button>` : rest.length ? `<button class="fill" data-act="open-export" data-id="${head().id}">Export</button>` : `<button class="fill" disabled>Preview the merge</button>`}</div>
    </section>${chatColumn(1)}</div>`;
  S.shown = new Set(sure.concat(rest).map((i) => i.id));
  S.animate = false;
  return html;
}

/* ---------- two branches of one chat ---------- */
function branchView() {
  const d = S.diff, all = d.sides.flat(), mem = (id) => all.find((m) => m.id === id), names = S.pair.map((id) => conv(id).title);
  const side = (id, value, ink) => `<button class="side ${ink}" data-bring="${id}" data-k="bring${id}" aria-pressed="${S.picks.has(id)}"><strong>${esc(value || mem(id).text)}</strong>${value ? `<span>${esc(mem(id).text)}</span>` : ""}<span class="quiet">${esc(names[ink === "a" ? 0 : 1])}</span></button>`;
  const both = d.sides[0].filter((m) => m.held);
  const html = `<div class="bench">${chatColumn(0)}
    <section class="sheet" aria-label="Changes since the branch"><header><h2>Since message ${d.fork}</h2><p class="summary">Both chats share messages 1 to ${d.fork}. Tick a memory to bring it to the other chat.</p></header>
      ${d.clashes.length ? `<div class="block"><h3>Decided differently</h3><p class="quiet">Pick one for both chats, or leave them different.</p><ul>${d.clashes.map((c) => `<li class="clash ${S.picks.has(c.a) || S.picks.has(c.b) ? "settled" : ""} ${S.keep.has(c.a) || S.keep.has(c.b) ? "keepboth" : ""}"><p>${c.before ? `Before the branch: ${esc(c.before)}` : esc(c.reason)}</p><div class="versus">${side(c.a, c.a_value, "a")}${side(c.b, c.b_value, "b")}</div></li>`).join("")}</ul></div>` : ""}
      ${d.updates.map((u) => { const ink = INK[S.pair.indexOf(u.from)]; return `<div class="block"><h3>Into ${esc(u.into_title)}</h3><ul>${u.items.map(({ memory: m, replaces, could_replace }) => `<li class="item ${ink} ${S.animate && !S.shown.has(m.id) ? "new" : ""}"><p>${esc(m.text)}</p><p class="meta">${KIND[m.kind]}, from ${fromMemory(m)}</p>
        ${could_replace.map((r) => `<p class="meta">${replaces.length ? `Replaces: <s>${esc(r.text)}</s>` : `Kept alongside: ${esc(r.text)}`}</p>`).join("")}
        ${could_replace.length ? `<button class="text meta" data-keep="${m.id}" data-k="keep${m.id}">${replaces.length ? "Keep both instead" : "Replace it instead"}</button>` : ""}</li>`).join("")}</ul></div>`; }).join("")}
      ${both.length ? `<div class="block"><h3>In both chats</h3><ul>${both.map((m) => `<li class="item both"><p>${esc(m.text)}</p></li>`).join("")}</ul></div>` : ""}
      ${S.data.haiku ? `<p class="summary"><button class="text" data-act="ask-cross">Look for more differences with Haiku</button></p>` : ""}
      <p class="summary"><button class="text" data-act="apart" data-k="apart">Collect into a separate context instead</button></p>
      <div class="dock"><p>${d.updates.map((u) => `${u.items.length} into ${esc(u.into_title)}`).join(", ") || "Nothing selected yet."}</p><button class="fill" data-act="preview-bring" data-k="preview" ${d.updates.length ? "" : "disabled"}>Preview the ${d.updates.length > 1 ? "updates" : "update"}</button></div>
    </section>${chatColumn(1)}</div>`;
  S.shown = new Set(d.updates.flatMap((u) => u.items.map((i) => i.memory.id)));
  S.animate = false;
  return html;
}

// Choosing one side of a difference drops the other side.
function pick(id, on) {
  S.picks[on ? "add" : "delete"](id);
  S.keep.delete(id);
  if (on) for (const c of S.diff?.clashes ?? []) if (c.a === id || c.b === id) { const other = c.a === id ? c.b : c.a; S.picks.delete(other); S.keep.delete(other); }
}

const updateNotes = (us) => us.map((u, i) => `<h3>${esc(u.into_title ?? u.title)}</h3><pre id="note${i}">${esc(u.text)}</pre>`).join("");

function dockText(p, pending) {
  if (p.open.length) return `Settle ${plural(p.open.length, "contradiction")} to continue.`;
  if (pending) return `${[p.added.length && plural(p.added.length, "memory", "memories") + " in", p.changed.length && p.changed.length + " updated", p.removed.length && p.removed.length + " out"].filter(Boolean).join(", ")}.`;
  return p.items.length ? `${plural(p.items.length, "memory", "memories")} in this context.` : "Nothing selected yet.";
}

/* ---------- bisect ---------- */
const placeOf = (x) => (x.via ? `Message ${x.at}, brought from ${fromMemory(x)}` : `<button class="text" data-act="source" data-id="${S.chat}" data-msg="${x.message_id}" data-quote="${esc(x.quote)}">Message ${x.at}</button>`);
const trailView = (t) => `<li class="trail" id="t${t.at(-1).id}" tabindex="-1"><ol>${t.map((x, i) => `<li>${x.short ? `<strong>${i < t.length - 1 ? `<s>${esc(x.short)}</s>` : esc(x.short)}</strong>` : ""}<p>${x.short || i === t.length - 1 ? esc(x.text) : `<s>${esc(x.text)}</s>`}</p><p class="meta">${placeOf(x)}</p></li>`).join("")}</ol></li>`;
const planView = (ts) => `<ul>${ts.map((t) => `<li class="item"><p>${esc(t.at(-1).text)}</p>${t.length > 1 ? `<p class="meta">Before: <s>${esc(t.at(-2).text)}</s></p>` : ""}<p class="meta">${placeOf(t.at(-1))}</p></li>`).join("")}</ul>`;

function bisectView() {
  const b = S.bis, c = conv(S.chat), ink = INK[S.pair.indexOf(S.chat)] ?? "ctx", on = S.asked.length > 0;
  const picker = `<div class="bar"><select id="chat" data-k="chat" aria-label="Chat to search">${S.data.conversations.map((x) => `<option value="${x.id}" ${x.id === S.chat ? "selected" : ""}>${esc(x.title)}, ${esc(x.source)}</option>`).join("")}</select></div>`;
  const page = (html) => `<section class="page bisect ${ink}">${html}</section>`;
  if (!b.steps.length) return page(`<h2>Nothing to search yet</h2>${picker}<p>No decisions were found in this chat.</p>`);
  if (!on) {
    const moved = b.trails.filter((t) => t.length > 1), still = b.trails.filter((t) => t.length === 1);
    return page(`<h2>Where did it go wrong?</h2>${picker}
      <p>${plural(b.steps.length, "message")} shaped the plan in “${esc(short(c.title, 60))}”. If the plan is wrong now, ${b.left ? `answer up to ${plural(b.left, "question")} and ContextForge finds` : "ContextForge shows"} the message that broke it.</p>
      <div class="bar"><button class="fill" data-act="bisect-start" data-k="start">Find the message</button></div>
      <div class="block"><h3>Decisions that changed</h3>${moved.length ? `<ul>${moved.map(trailView).join("")}</ul>` : `<p class="quiet">None. Every decision still stands as it was first said.</p>`}</div>
      ${still.length ? `<div class="block"><h3>Never changed</h3>${planView(still)}</div>` : ""}`);
  }
  // A long chat shows only the known ends and the messages around the question.
  const near = b.steps.map((n, i) => ({ n, i: i + 1 })).filter(({ i }) => b.steps.length <= 14 || i === b.good || i === b.bad || Math.abs(i - b.mid) <= 2);
  const strip = `<ol class="strip" aria-hidden="true">${near.map(({ n, i }, k) => `${k && i - near[k - 1].i > 1 ? `<li class="out">…</li>` : ""}<li class="${i === b.mid ? "now" : i <= b.good || i >= b.bad ? "out" : ""}">${n}</li>`).join("")}</ol>
    <p class="quiet">${b.good ? `Right at message ${b.steps[b.good - 1]}, wrong by` : "Wrong by"} message ${b.steps[b.bad - 1]}.</p>`;
  const back = `<button class="text" data-act="bisect-back" data-k="back">${S.asked.length > 1 ? "Undo the last answer" : "Stop"}</button>`;
  if (b.found) return page(`${strip}<h2 tabindex="-1">It went wrong at message ${b.at}</h2>
      <p>${b.previous ? `A branch from message ${b.at - 1} leaves this change out. You can then bring back the later decisions you still want.` : "This was the first message, so there is nothing earlier to branch from."}</p>
      <div class="bar">${b.previous ? `<button class="fill" data-act="open-branch" data-id="${S.chat}" data-msg="${b.previous}" data-seq="${b.at - 1}" data-next="merge" data-title="${esc(`${short(c.title, 150)} without message ${b.at}`)}">Branch from message ${b.at - 1}</button>` : ""}<button class="line" data-act="source" data-id="${S.chat}" data-msg="${b.message}">Read message ${b.at}</button>${back}</div>
      <div class="block"><h3>What it changed</h3><ul>${b.changes.map(trailView).join("")}</ul></div>`);
  const known = b.good ? b.steps[b.good - 1] : 0, fresh = b.plan.filter((t) => t.at(-1).at > known), old = b.plan.filter((t) => t.at(-1).at <= known);
  return page(`${strip}<h2 id="q">Was the plan still right after message ${b.at}?</h2>
      <div class="bar"><button class="line" data-act="bisect-answer" data-right="1" data-k="right" aria-describedby="q">Still right</button><button class="line" data-act="bisect-answer" data-k="wrong" aria-describedby="q">Already wrong</button>${back}<span class="quiet">Up to ${plural(b.left, "question")} left</span></div>
      <div class="block"><h3>${known ? `New since message ${known}` : "The plan at that point"}</h3>${planView(fresh)}</div>
      ${old.length ? `<div class="block"><h3>Unchanged since message ${known}</h3>${planView(old)}</div>` : ""}`);
}

/* ---------- graph ---------- */
function graphView() {
  const kids = (id) => S.data.conversations.filter((c) => (conv(c.forked_from) ? c.forked_from : null) === id).flatMap((c) => [c, ...kids(c.id)]);
  const cs = kids(null), step = 46, left = 32, lane = 104, pos = new Map(), out = [];
  const byId = new Map(cs.flatMap((c) => c.path.map((m, i) => [m.id, { ...m, up: c.path[i - 1]?.id }]))), xs = new Map();
  const xOf = (id) => { // an update sits to the right of both messages it joins
    if (!xs.has(id)) { const m = byId.get(id); xs.set(id, Math.max(m.up ? xOf(m.up) + step : left, m.from && byId.has(m.from) ? xOf(m.from) + step : 0)); }
    return xs.get(id);
  };
  const contextRow = cs.length, lastX = Math.max(...cs.map((c) => xOf(c.path.at(-1).id))) + step;
  cs.forEach((c, row) => {
    const ink = c.id === S.pair[0] ? "a" : c.id === S.pair[1] ? "b" : "ctx", y = 62 + row * lane;
    let prev = null;
    const dots = [];
    c.path.forEach((m, i) => {
      if (pos.has(m.id)) return (prev = pos.get(m.id));
      const at = { x: xOf(m.id), y };
      if (prev) out.push(line(prev, at, ink));
      pos.set(m.id, at);
      prev = at;
      dots.push(`<g role="button" tabindex="0" data-act="source" data-id="${c.id}" data-msg="${m.id}" aria-label="${esc(c.title)}, message ${i + 1}: ${esc(m.text)}"><title>${esc(m.text)}</title><circle class="hit" cx="${at.x}" cy="${y}" r="16" fill="transparent"/><circle ${m.role === "update" ? 'class="both"' : ""} cx="${at.x}" cy="${y}" r="${{ user: 9, update: 12 }[m.role] ?? 6}" fill="${m.role === "assistant" ? "var(--paper)" : "var(--ink)"}" stroke="var(--ink)" stroke-width="3"/></g>`);
    });
    if (c.path.every((m) => pos.get(m.id).y !== y)) { // a branch with no messages of its own yet
      const at = { x: prev.x + step, y };
      out.push(line(prev, at, ink).replace("/>", ' stroke-dasharray="2 7" stroke-linecap="round"/>'));
      dots.push(`<circle cx="${at.x}" cy="${y}" r="6" fill="var(--paper)" stroke="var(--ink)" stroke-width="3" stroke-dasharray="3 3"/>`);
      prev = at;
    }
    c.end = prev;
    const own = c.path.find((m) => pos.get(m.id).y === y);
    const nameX = (own ? pos.get(own.id).x : prev.x) - 9, parent = c.forked_from && conv(c.forked_from);
    out.push(`<g class="${ink}">${dots.join("")}<text class="name" x="${nameX}" y="${y - 26}">${esc(short(c.title, 44))}</text><text class="small" x="${nameX}" y="${y + 34}">${esc(parent ? `Branch of ${short(parent.title, 40)}` : c.source)}, ${plural(c.memories.length, "memory", "memories")}</text></g>`);
  });
  // Lines go first so they pass under the dots.
  for (const m of byId.values()) if (m.from && pos.has(m.from)) out.unshift(line(pos.get(m.from), pos.get(m.id), "both"));
  let x = lastX + 40, y = 62 + contextRow * lane;
  for (const ctx of S.data.contexts) {
    let prev = null, startX = x;
    for (const k of ctx.commits) {
      const at = { x, y };
      for (const id of k.sources) { const c = conv(id); if (c) out.push(line(c.end, at, c.id === S.pair[0] ? "a" : c.id === S.pair[1] ? "b" : "ctx")); }
      if (prev) out.push(line(prev, at, "both"));
      out.push(`<g class="both" role="button" tabindex="0" data-act="commit" data-id="${k.id}" aria-label="${esc(ctx.title)}: ${esc(k.label)}"><title>${esc(k.label)}</title><circle class="hit" cx="${x}" cy="${y}" r="20" fill="transparent"/><circle cx="${x}" cy="${y}" r="${k.kind === "merge" ? 12 : 7}" fill="${k.kind === "start" ? "var(--paper)" : "var(--ink)"}" stroke="var(--ink)" stroke-width="3"/></g>`);
      prev = at;
      x += 64;
    }
    out.push(`<g class="both"><text class="name" x="${startX - 9}" y="${y + 42}">${esc(short(ctx.title, 44))}</text><text class="small" x="${startX - 9}" y="${y + 62}">${plural(ctx.commits.at(-1).state.length, "memory", "memories")}</text></g>`);
    x = lastX + 40;
    y += lane;
  }
  const w = Math.max(900, lastX + 560, ...S.data.contexts.map((c) => lastX + 80 + c.commits.length * 64)), h = y;
  return `<section class="page"><h2>Where it came from</h2><p>Filled dots are your messages, open dots are replies, and large violet dots are updates brought from another branch. Open any message to read it or branch from it.</p><div class="scroll"><svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="group" aria-label="Conversation graph">${out.join("")}</svg></div></section>`;
}
const short = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
const line = (p, q, ink) => `<path class="${ink}" d="M${p.x} ${p.y}${p.y === q.y ? `H${q.x}` : `C${(p.x + q.x) / 2} ${p.y} ${(p.x + q.x) / 2} ${q.y} ${q.x} ${q.y}`}" fill="none" stroke="var(--ink)" stroke-width="3"/>`;

/* ---------- history ---------- */
function historyView() {
  const c = context(), now = head().id;
  return `<section class="page"><h2>${esc(c.title)}</h2>
    <div class="bar">${S.data.contexts.length > 1 ? `<select id="ctx" aria-label="Context">${S.data.contexts.map((x) => `<option value="${x.id}" ${x.id === c.id ? "selected" : ""}>${esc(x.title)}</option>`).join("")}</select>` : ""}
      <button class="fill" data-act="open-export" data-id="${now}">Export</button><button class="line" data-act="open-checkpoint">Save a checkpoint</button><button class="line" data-act="open-context">New context</button></div>
    <ol>${[...c.commits].reverse().map((k) => `<li class="commit"><div><h3>${esc(k.label)}</h3><p class="quiet">${new Date(k.created * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}, ${plural(k.state.length, "memory", "memories")}${k.sources.length ? `, from ${k.sources.map((id) => esc(conv(id)?.title ?? "a deleted chat")).join(" and ")}` : ""}</p></div>
      <div class="acts">${k.id === now ? "<span>Current</span>" : `<button class="text" data-act="rollback" data-id="${k.id}">Roll back to this</button>`}<button class="text" data-act="commit" data-id="${k.id}">View</button></div></li>`).join("")}</ol></section>`;
}

/* ---------- dialogs ---------- */
function open(title, body, footer = "", ink = "ctx") {
  dialog.className = ink;
  dialog.innerHTML = `<header><h2 id="dialog-title">${esc(title)}</h2><button class="text" data-act="close">Close</button></header><div class="body" tabindex="-1">${body}</div>${footer ? `<footer>${footer}</footer>` : ""}`;
  if (!dialog.open) dialog.showModal();
}

async function openChat(id, msg, quote) {
  const c = conv(id), side = S.pair.indexOf(id);
  if (!c) return toast("That chat was deleted. Only its quotes were kept.");
  const { messages } = await api("conversation?id=" + encodeURIComponent(id));
  const mark = (t) => { const i = quote ? t.indexOf(quote) : -1; return i < 0 ? esc(t) : esc(t.slice(0, i)) + `<mark>${esc(quote)}</mark>` + esc(t.slice(i + quote.length)); };
  open(c.title, messages.map((m, i) => `<article class="msg ${m.role}" id="m${m.id}"><div><span>${m.seq}. ${{ user: "You", assistant: esc(c.source), document: "Document", update: "Approved update" }[m.role]}</span>${m.role === "update" && i === messages.length - 1 ? `<button class="text" data-act="undo-bring" data-id="${id}" data-msg="${m.id}">Undo this update</button>` : ""}<button class="text" data-act="open-branch" data-id="${id}" data-msg="${m.id}" data-seq="${m.seq}">Branch from here</button></div><p>${m.id === msg ? mark(m.text) : esc(m.text)}</p></article>`).join(""),
    `<button class="text" data-act="open-delete" data-id="${id}">Delete chat</button>${c.session ? "" : `<button class="line" data-act="open-message" data-id="${id}">Add a message</button>`}`, INK[side] ?? "ctx");
  const el = msg && document.getElementById("m" + msg);
  if (el) el.scrollIntoView({ block: "center" }); else $(".body", dialog).scrollTop = 0;
}

const form = (act, fields, button, data = "") => [`<form id="f" data-submit="${act}" ${data}>${fields}</form>`, `<button class="fill" form="f">${button}</button>`];
const input = (name, label, value = "") => `<label class="field"><span>${label}</span><input name="${name}" value="${esc(value)}" maxlength="200" required></label>`;

async function showExport(id, format = "markdown") {
  const { text } = await api(`export?commit=${encodeURIComponent(id)}&format=${format}`);
  open("Export context", `<div class="bar">${[["markdown", "With quotes"], ["short", "Short"], ["claude", "Claude"], ["json", "JSON"]].map(([f, l]) => `<button class="${f === format ? "fill" : "line"}" aria-pressed="${f === format}" data-act="open-export" data-id="${id}" data-format="${f}">${l}</button>`).join("")}</div><pre id="package">${esc(text)}</pre>`,
    `<p>About ${plural(Math.ceil(text.length / 4), "token")}</p><button class="line" data-act="download" data-format="${format}">Download</button><button class="fill" data-act="copy">Copy</button>`);
}

const haikuNote = "This sends the text to Anthropic through Claude Code on this computer and counts towards your Claude usage. The offline reader sends nothing.";

/* ---------- sessions from Claude Code and Codex ---------- */
const ago = (t) => {
  const s = Date.now() / 1000 - t, f = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  return s < 3600 ? f.format(-Math.round(s / 60), "minute") : s < 86400 ? f.format(-Math.round(s / 3600), "hour") : f.format(-Math.round(s / 86400), "day");
};

function sessionList(find = "") {
  const want = find.toLowerCase().split(/\s+/), hits = S.found.filter((s) => want.every((w) => `${s.title} ${s.project} ${s.tool}`.toLowerCase().includes(w)));
  return hits.map((s) => {
    const kin = S.found.filter((x) => x.family === s.family && x.id !== s.id);
    return `<li class="mem"><input type="checkbox" id="s${s.id}" name="session" value="${s.id}" ${s.imported || S.wanted.has(s.id) ? "checked" : ""} ${s.imported ? "disabled" : ""}><div><label for="s${s.id}">${esc(s.title)}</label>
      <p class="meta"><b>${s.tool}</b>, ${esc(s.project)}, ${ago(s.updated)}${s.imported ? ", already added" : ""}${kin.some((x) => !x.imported) ? `. <button type="button" class="text" data-act="pick-kin" data-family="${s.family}">Pick all ${kin.length + 1} branches of this chat</button>` : ""}</p></div></li>`;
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

/* ---------- actions ---------- */
const acts = {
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
  demo: async (d) => { await api("demo", { name: d.name }); await load(); },
  "open-file": () => open("Import a chat", ...form("import", `<p class="summary">Use a Claude or ChatGPT data export (conversations.json), a Markdown handoff, or pasted text with “User:” and “Assistant:” lines. It stays on this computer.</p>
    <label class="field"><span>Choose a file</span><input type="file" name="file" accept=".json,.md,.txt"></label>${`<label class="field"><span>Or paste the chat</span><textarea name="text"></textarea></label><label class="field"><span>Name for pasted text</span><input name="name" maxlength="200"></label>`}`, "Import")),
  read: (d) => openChat(d.id),
  source: (d) => openChat(d.id, d.msg, d.quote),
  "open-branch": (d) => open("Branch the chat", ...form("branch", `<p class="summary">The branch keeps messages 1 to ${esc(d.seq)}. The original chat does not change.</p>${input("title", "Name this branch", d.title)}`, "Create branch", `data-id="${d.id}" data-msg="${d.msg}" data-next="${d.next ?? "graph"}"`)),
  "open-message": (d) => open("Add a message", ...form("message", `<p class="summary">Continue in Claude or ChatGPT, then paste the new messages here.</p><label class="field"><span>Written by</span><select name="role"><option value="user">You</option><option value="assistant">The AI</option></select></label><label class="field"><span>Message</span><textarea name="text" required></textarea></label>`, "Add message", `data-id="${d.id}"`)),
  "open-delete": (d) => open("Delete this chat?", `<p>“${esc(conv(d.id).title)}” is removed for good. Quotes already merged or brought to another chat stay there.</p>`, `<button class="line" data-act="close">Keep it</button><button class="fill" data-act="delete" data-id="${d.id}">Delete chat</button>`),
  delete: async (d) => { await api("delete", { conversation: d.id }); dialog.close(); await load(); toast("Chat deleted."); },
  "ask-haiku": (d) => open("Summarise with Haiku", `<p>Haiku reads “${esc(conv(d.id).title)}” and replaces its summary, topics and memories. Any memory whose quote is not word for word in the chat is thrown away.</p><p class="summary">${haikuNote}</p>`, `<button class="line" data-act="close">Cancel</button><button class="fill" data-act="haiku" data-id="${d.id}">Send to Haiku</button>`),
  haiku: async (d, b) => {
    b.disabled = true; b.textContent = "Haiku is reading";
    const r = await api("read", { conversation: d.id, reader: "haiku" });
    dialog.close(); await load();
    toast(r.dropped ? `Done. ${plural(r.dropped, "memory", "memories")} dropped for lacking an exact quote.` : "Done. Every memory has an exact quote.");
  },
  "ask-cross": () => open("Look for more contradictions", `<p>Haiku compares the memories of both chats and flags clashes the offline rules cannot see. You still settle each one.</p><p class="summary">${haikuNote}</p>`, `<button class="line" data-act="close">Cancel</button><button class="fill" data-act="cross">Send to Haiku</button>`),
  cross: async (d, b) => {
    b.disabled = true; b.textContent = "Haiku is comparing";
    const r = await api("crosscheck", { a: S.pair[0], b: S.pair[1] });
    dialog.close(); await refresh();
    toast(`Haiku flagged ${plural(r.found, "contradiction")}. ${S.diff ? "New ones appear under Decided differently." : "They appear when you tick either side."}`);
  },
  apart: async () => { S.apart = !S.apart; S.picks.clear(); S.keep.clear(); S.choices = {}; await refresh(); },
  "preview-bring": async () => {
    if (await catchUp(true)) return toast("New messages came in. Look over your picks, then preview again.");
    S.approving = { a: S.pair[0], b: S.pair[1], picks: [...S.picks], keep: [...S.keep], hash: S.diff.hash };
    open(S.diff.updates.length > 1 ? "Preview the updates" : "Preview the update", `<p class="summary">Each chat below gets one new message, word for word as shown.</p>${updateNotes(S.diff.updates)}`,
      `<button class="line" data-act="close">Keep editing</button><button class="fill" data-act="bring">Approve</button>`);
  },
  bring: async (d, b) => {
    b.disabled = true;
    let done;
    try { ({ done } = await api("bring", S.approving)); } catch (e) { dialog.close(); await load(); throw e; }
    S.done = done; S.picks.clear(); S.keep.clear();
    await load();
    const live = (u) => { const c = conv(u.conversation); return c.session && S.data.connected[c.source].on; }, off = done.map((u) => conv(u.conversation)).find((c) => c.session && !S.data.connected[c.source].on);
    open(done.length > 1 ? "Both chats updated" : `${done[0].title} updated`, `<p class="summary">${done.every(live) ? "Nothing to paste. Your next message in the live session carries the update with it, and you can undo it until then." : `ContextForge has the update. ${done.some(live) ? "One live chat gets it with your next message there. The other" : "The live chat"} does not have it yet, so paste it there before you continue${off ? `, or <button class="text" data-act="open-connect">connect ${esc(off.source)}</button> to have it delivered` : ""}.`}</p>${updateNotes(done)}`,
      `<button class="text" data-act="undo-bring">Undo</button>${done.map((u, i) => live(u) ? "" : `<button class="line" data-act="copy" data-from="note${i}">Copy for ${esc(short(u.title, 28))}</button>`).join("")}<button class="fill" data-act="close">Done</button>`);
  },
  "undo-bring": async (d) => { await api("undo-updates", { done: d.id ? [{ conversation: d.id, message: d.msg }] : S.done }); dialog.close(); await load(); toast("Update undone."); },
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
    S.undo = before; S.picks.clear(); S.choices = {};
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
  copy: async (d) => { await navigator.clipboard.writeText($("#" + (d.from ?? "package")).textContent); toast("Copied."); },
  download: (d) => {
    const a = document.createElement("a"), ext = { markdown: "md", short: "md", claude: "xml", json: "json" }[d.format];
    a.href = URL.createObjectURL(new Blob([$("#package").textContent], { type: "text/plain" }));
    a.download = `context.${ext}`; a.click(); URL.revokeObjectURL(a.href);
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
    if (r.ids.length > 1) S.pair = r.ids.slice(0, 2); else S.pair[S.data.conversations.length ? 1 : 0] = r.ids[0];
    S.apart = false; S.choices = {};
    toast(`Added ${plural(r.ids.length, "chat")}.${r.gaps ? " The start of one was no longer on this computer, so it begins later." : ""}`);
  },
  import: async (f) => {
    const file = f.file.files[0], text = file ? await file.text() : f.text.value;
    const { ids } = await api("import", { name: file ? file.name : f.name.value || "Pasted chat", text });
    toast(`Imported ${plural(ids.length, "chat")}.`);
    if (S.data.conversations.length) S.pair[1] = ids[0];
  },
  branch: async (f) => {
    const { id } = await api("branch", { conversation: f.dataset.id, message: f.dataset.msg, title: f.title.value });
    const merge = f.dataset.next === "merge";
    S.pair = [f.dataset.id, id]; S.view = f.dataset.next; S.apart = false; S.picks.clear(); S.keep.clear();
    toast(merge ? "Branch created. Tick the decisions you still want in it." : "Branch created. Add messages to take it further.");
  },
  message: async (f) => { await api("message", { conversation: f.dataset.id, role: f.role.value, text: f.text.value }); toast("Message added and memories updated."); },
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
    } else toast(e.message);
  } finally { document.body.removeAttribute("aria-busy"); }
};

document.addEventListener("click", (e) => {
  const v = e.target.closest("[data-view]"), a = e.target.closest("[data-act]"), c = e.target.closest("[data-choose]"), bring = e.target.closest("[data-bring]"), keep = e.target.closest("[data-keep]");
  if (v) { S.view = v.dataset.view; S.asked = []; if (S.data) S.view === "bisect" ? guard(refresh) : render(); window.scrollTo(0, 0); }
  else if (a) guard(() => acts[a.dataset.act](a.dataset, a));
  else if (bring) { pick(bring.dataset.bring, !S.picks.has(bring.dataset.bring)); S.animate = e.detail > 0; guard(refresh); }
  else if (keep) { S.keep[S.keep.has(keep.dataset.keep) ? "delete" : "add"](keep.dataset.keep); guard(refresh); }
  else if (c) {
    const { key, choose } = c.dataset;
    if (S.choices[key] === choose) delete S.choices[key]; else S.choices[key] = choose;
    S.animate = e.detail > 0;
    guard(refresh);
  } else if (e.target === dialog) dialog.close();
});
document.addEventListener("keydown", (e) => {
  const g = e.target.closest?.("svg [role=button]");
  if (g && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); guard(() => acts[g.dataset.act](g.dataset, g)); }
});
let pointer = false; // keyboard picks appear at once, pointer picks slide in
document.addEventListener("pointerdown", () => (pointer = true), true);
document.addEventListener("keydown", () => (pointer = false), true);
document.addEventListener("change", (e) => {
  const t = e.target, d = t.dataset;
  if (t.name === "session") return void S.wanted[t.checked ? "add" : "delete"](t.value);
  if (d.mem) pick(d.mem, t.checked);
  else if (d.topic !== undefined) for (const m of S.diff ? S.diff.sides[d.side] : conv(S.pair[d.side]).memories) { if (m.topic === d.topic && !(S.diff ? m.held : S.prev.inside.includes(m.id))) pick(m.id, t.checked); }
  else if (d.side !== undefined) { S.pair[d.side] = t.value; S.choices = {}; S.picks.clear(); S.keep.clear(); return guard(load); }
  else if (t.id === "chat") { S.chat = t.value; S.asked = []; }
  else if (t.id === "ctx") { S.ctx = t.value; S.choices = {}; }
  else return;
  S.animate = pointer;
  guard(refresh);
});
document.addEventListener("input", (e) => { if (e.target.id === "find") $("#found").innerHTML = sessionList(e.target.value); });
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

guard(load);
