"use strict";
// What is drawn. Every merge decision happens on the server; these functions only show it.
const $ = (s, el = document) => el.querySelector(s);
const main = $("#main"), dialog = $("#dialog"), toastEl = $("#toast");
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const plural = (n, one, many = one + "s") => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;
const short = (s, n) => (s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s);
const KIND = { decision: "Decision", constraint: "Limit", fact: "Fact", rejected: "Ruled out", question: "Open question" };
const UNSURE = { ai: "The AI said this and you never confirmed it", question: "Still an open question", implied: "You said this, but did not word it as a decision" };
const LEAN = /^(so|then|since|because|therefore|otherwise|that means|which means|in that case)$/i;
const INK = ["a", "b"];
const icon = (d) => `<svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true"><path d="${d}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="square"/></svg>`;
const ICON = { left: icon("M16 10H4M9 4.5 3.5 10 9 15.5"), right: icon("M4 10h12M11 4.5l5.5 5.5-5.5 5.5"), both: icon("M4 7h12M4 13h12"), out: icon("M5 5l10 10M15 5L5 15") };

const S = { view: "map", data: null, project: null, ctx: null, pair: [null, null], picks: new Set(), keep: new Set(), settled: new Set(), choices: {}, prev: null, diff: null, map: null,
  apart: false, chat: null, bis: null, asked: [], shown: new Set(), animate: false, cur: null, opened: null, unfolded: new Set(), tour: null };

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
const inkFor = (id) => INK[S.pair.indexOf(id)] ?? "ctx";
const ago = (t) => {
  const s = Date.now() / 1000 - t, f = new Intl.RelativeTimeFormat("en", { numeric: "auto", style: "narrow" });
  return s < 60 ? "now" : s < 3600 ? f.format(-Math.round(s / 60), "minute") : s < 86400 ? f.format(-Math.round(s / 3600), "hour") : f.format(-Math.round(s / 86400), "day");
};
const when = (t) => (t ? new Date(t * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "Before history was kept");
const options = (chosen, not) => { // chats grouped by project
  const groups = Map.groupBy ? Map.groupBy(S.data.conversations, (c) => c.project ?? "") : S.data.conversations.reduce((m, c) => m.set(c.project ?? "", [...(m.get(c.project ?? "") ?? []), c]), new Map());
  return [...groups].map(([p, cs]) => `<optgroup label="${esc(p || "No project")}">${cs.map((x) => `<option value="${x.id}" ${x.id === chosen ? "selected" : ""} ${x.id === not ? "disabled" : ""}>${esc(x.title)}, ${esc(x.source)}</option>`).join("")}</optgroup>`).join("");
};

/* ---------- side: projects and chats ---------- */
function treeView() {
  const cs = S.data.conversations, want = $("#search").value.trim().toLowerCase();
  if (want) {
    const words = want.split(/\s+/), hit = (t) => words.every((w) => t.toLowerCase().includes(w));
    const chats = cs.filter((c) => hit(`${c.title} ${c.project ?? ""} ${c.source}`)), seen = new Set();
    const said = cs.flatMap((c) => c.memories.map((m) => ({ c, m }))).filter(({ m }) => hit(m.text) && !seen.has(m.id) && seen.add(m.id)).slice(0, 40);
    return `<h2>Chats</h2><ul>${chats.map((c) => chatLine(c, 0)).join("") || `<li class="quiet">None</li>`}</ul>
      <h2>Decisions</h2><ul>${said.map(({ c, m }) => `<li><button class="found" data-act="source" data-id="${m.conversation_id}" data-msg="${m.message_id}" data-quote="${esc(m.quote)}">${esc(short(m.text, 110))}<small>${esc(short(m.title, 40))}, message ${m.seq}</small></button></li>`).join("") || `<li class="quiet">None</li>`}</ul>`;
  }
  const projects = new Map();
  for (const c of cs) projects.set(c.project, Math.max(projects.get(c.project) ?? 0, c.updated ?? c.created));
  const branch = (c, depth) => chatLine(c, depth) + kids(c.id).map((k) => branch(k, depth + 1)).join("");
  const kids = (id) => cs.filter((c) => c.forked_from === id && c.project === conv(id).project).sort((a, b) => a.created - b.created);
  const root = (c) => !conv(c.forked_from) || conv(c.forked_from).project !== c.project;
  return [...projects].sort((a, b) => b[1] - a[1]).map(([p]) => `<section><h2><button data-act="project" data-project="${esc(p ?? "")}" ${p === S.project ? 'aria-current="true"' : ""}>${esc(p ?? "No project")}</button></h2>
    <ul>${cs.filter((c) => c.project === p && root(c)).sort((a, b) => (b.updated ?? 0) - (a.updated ?? 0)).map((c) => branch(c, 0)).join("")}</ul></section>`).join("");
}
const chatLine = (c, depth) => `<li><button class="chatline ${inkFor(c.id)}" style="--depth:${Math.min(depth, 6)}" data-act="chat" data-id="${c.id}" data-k="chat${c.id}" title="${esc(c.title)}, ${esc(c.source)}" ${S.pair.includes(c.id) ? 'aria-current="true"' : ""}><span>${esc(c.title)}</span>${c.waiting ? `<b title="Approved, not delivered yet">${plural(c.waiting, "update")}</b>` : `<small>${ago(c.updated ?? c.created)}</small>`}</button></li>`;

const emptyView = () => `<section class="empty"><h2><span class="a">Branch a chat.</span><span class="b">Bring back what matters.</span></h2>
  <p>Take one idea into its own chat while the main one carries on. Then see what each side decided, and move single decisions either way.</p>
  <div class="bar"><button class="fill" data-act="tour">Take the two-minute tour</button><button class="line" data-act="open-import">Add your own chats</button><button class="text" data-act="demo" data-name="chats">Try merging two separate chats</button></div>
  <p class="quiet">The tour uses made-up chats. This page sends nothing anywhere.</p></section>`;

/* ---------- map ---------- */
const LANE = 26;
function mapView() {
  const chats = new Map(S.map.map((c) => [c.id, c])), rows = [];
  const kids = (id) => S.map.filter((c) => c.parent === id);
  const emit = (c) => {
    rows.push({ chat: c, head: true });
    const wait = kids(c.id).sort((a, b) => a.split - b.split);
    const whole = c.steps.length <= 14 || S.unfolded.has(c.id), hide = whole ? [] : c.steps.slice(4, -7);
    for (const s of c.steps) {
      while (wait.length && wait[0].split < s.at) emit(wait.shift());
      if (rows.at(-1).chat !== c) rows.push({ chat: c, again: true });
      if (hide[0] === s) rows.push({ chat: c, more: hide.length });
      if (!hide.includes(s)) rows.push({ chat: c, step: s });
    }
    wait.forEach(emit);
  };
  S.map.filter((c) => !chats.has(c.parent)).forEach(emit);
  // A line lasts until its last own row, its last split or the last merge that leaves it.
  const span = new Map(), last = (id, i) => span.has(id) && (span.get(id).end = Math.max(span.get(id).end, i));
  rows.forEach((r, i) => {
    if (r.head) span.set(r.chat.id, { start: i, end: i });
    last(r.chat.id, i);
    if (r.head && r.chat.parent) last(r.chat.parent, i);
    if (r.step?.from) last(r.step.from, i);
  });
  const ends = []; // column -> the row where its current line ends
  for (const s of [...span.values()].sort((a, b) => a.start - b.start)) {
    s.col = ends.findIndex((e) => e < s.start);
    if (s.col < 0) s.col = ends.length;
    ends[s.col] = s.end;
  }
  const width = ends.length * LANE + 14, x = (id) => span.get(id).col * LANE + 12;
  const curve = (from, to, ink) => `<svg class="curve ${ink}" width="${width}" height="22" aria-hidden="true"><path d="M${x(from)} 0C${x(from)} 14 ${x(to)} 4 ${x(to)} 22"/></svg>`;
  const lanes = (r, i) => `<div class="lanes" style="width:${width}px">${[...span].filter(([, s]) => s.start <= i && i <= s.end).map(([id, s]) => `<i class="${inkFor(id)} ${i === s.start ? "start" : ""} ${i === s.end ? (r.step?.from === id ? "gone" : "end") : ""}" style="left:${x(id)}px"></i>`).join("")}
    ${r.head && r.chat.parent && span.has(r.chat.parent) ? curve(r.chat.parent, r.chat.id, inkFor(r.chat.id)) : ""}${r.step?.from && span.has(r.step.from) ? curve(r.step.from, r.chat.id, "both") : ""}
    ${r.more || r.again ? "" : `<b class="${r.step?.from ? "both big" : inkFor(r.chat.id)} ${r.head ? "open" : r.step.changes.every((m) => m.unsure) ? "open" : ""}" style="left:${x(r.chat.id)}px"></b>`}</div>`;
  const body = (r) => {
    const c = conv(r.chat.id), up = conv(r.chat.parent);
    if (r.head) return `<div class="say"><h3>${esc(c.title)}</h3><p class="meta">${esc(c.source)}, ${plural(r.chat.messages, "message")}${up ? `, split off after message ${r.chat.split} of ${esc(short(up.title, 40))}` : ""}</p></div>
      <div class="acts">${up ? `<button class="line small" data-act="review" data-a="${up.id}" data-b="${c.id}" data-tour="review${esc(c.title)}">Review against ${esc(short(up.title, 24))}</button>` : ""}<button class="text" data-act="read" data-id="${c.id}">Read</button><button class="text" data-act="open-organise" data-id="${c.id}">Organise</button></div>`;
    if (r.again) return `<div class="say again">${esc(short(c.title, 60))} carries on</div>`;
    if (r.more) return `<div class="say"><button class="text" data-act="unfold" data-id="${c.id}">Show ${plural(r.more, "more message")} that changed the plan</button></div>`;
    return `<button class="num" data-act="source" data-id="${c.id}" data-msg="${r.step.message}" data-quote="${esc(r.step.from ? "" : r.step.changes[0].quote)}" title="Message ${r.step.at}" aria-label="Message ${r.step.at}">${r.step.at}</button>
      <div class="say">${r.step.from ? `<p class="meta both">Brought from ${esc(conv(r.step.from)?.title ?? "a deleted chat")}</p>` : ""}${r.step.changes.map((m) => `<p class="${m.unsure ? "quiet" : ""}">${esc(m.text)}</p>${m.was.map((w) => `<p class="meta">Was: <s>${esc(w)}</s></p>`).join("")}${m.unsure ? `<p class="flag">${UNSURE[m.unsure]}</p>` : ""}`).join("")}</div>`;
  };
  return `<section class="map"><h2>${esc(S.project ?? "Chats without a project")}</h2><p class="lede">Each line is a chat. Only the messages that changed the plan are shown, with their numbers.</p>
    <ol>${rows.map((r, i) => `<li class="maprow ${inkFor(r.chat.id)} ${r.head ? "branch" : ""}" ${r.more || r.again ? "" : `data-row="${r.chat.id}${r.step?.at ?? ""}" tabindex="${i ? -1 : 0}"`}>${lanes(r, i)}${body(r)}</li>`).join("")}</ol></section>`;
}

/* ---------- review: two branches of one chat ---------- */
const mem = (id) => S.diff.sides.flat().find((m) => m.id === id);

function reviewRows() {
  const d = S.diff, busy = new Set(d.clashes.flatMap((c) => [c.a, c.b]));
  const rows = d.clashes.map((c) => ({ key: `${c.a}|${c.b}`, clash: c, ids: [c.a, c.b], out: mem(c.a).left_out && mem(c.b).left_out }));
  for (const s of [1, 0]) for (const m of d.sides[s]) if (!m.held && !busy.has(m.id)) rows.push({ key: m.id, side: s, m, ids: [m.id], out: m.left_out });
  return rows;
}

function reviewView() {
  const d = S.diff, [a, b] = S.pair.map(conv), rows = reviewRows(), live = rows.filter((r) => !r.out), out = rows.filter((r) => r.out);
  const both = d.sides[0].filter((m) => m.held), first = (live[0] ?? {}).key;
  const list = (rs) => `<ol>${rs.map((r) => rowView(r, r.key === (S.cur ?? first))).join("")}</ol>`;
  const part = (title, rs, extra = "") => (rs.length ? `<section class="part"><h3>${title} ${extra}</h3>${list(rs)}</section>` : "");
  const only = (s) => {
    const rs = live.filter((r) => r.side === s), clear = rs.filter((r) => !r.m.unsure && !S.picks.has(r.m.id));
    return part(`Only in ${esc(short([a, b][s].title, 60))}`, rs, clear.length > 1 ? `<button class="text" data-act="bring-clear" data-side="${s}">Bring the ${clear.length} clear ones</button>` : "");
  };
  const html = `<section class="review"><header class="facing">${who(0)}<button class="swap" data-act="swap" title="Swap sides" aria-label="Swap sides">${icon("M3 7h13M12 3l4.5 4L12 11M17 13H4M8 9l-4.5 4L8 17")}</button>${who(1)}</header>
    ${rows.length ? "" : `<p class="lede">Nothing to review. ${both.length ? "Everything decided since the split is in both chats." : `No decisions were found after message ${d.fork}. Add the messages you wrote after branching, and new ones appear here.`}</p>`}
    ${part("Decided differently", live.filter((r) => r.clash))}${only(1)}${only(0)}
    ${both.length ? `<details class="part"><summary>In both chats (${both.length})</summary><ul>${both.map((m) => `<li class="same">${esc(m.text)}</li>`).join("")}</ul></details>` : ""}
    ${out.length ? `<details class="part" data-fold="out" ${S.unfolded.has("out") ? "open" : ""}><summary>Left out (${out.length})</summary>${list(out)}</details>` : ""}
    <p class="aside">${S.data.reader ? `<button class="text" data-act="ask-cross">Look for more differences with ${esc(S.data.reader.name)}</button>` : ""}<button class="text" data-act="apart">Collect into a separate context instead</button></p>
    ${dockView(live)}</section>`;
  S.animate = false;
  return html;
}

function who(side) {
  const c = conv(S.pair[side]), n = S.diff.sides[side].length, on = S.data.connected[c.source]?.on;
  return `<div class="who ${INK[side]}"><div class="name" title="${esc(c.title)}"><h2>${esc(c.title)}</h2><select data-side="${side}" data-k="side${side}" aria-label="${side ? "Right" : "Left"} chat">${options(c.id, S.pair[1 - side])}</select></div>
    <p class="meta">${plural(n, "decision")} since message ${S.diff.fork}. <button class="text" data-act="read" data-id="${c.id}">Read the chat</button>${c.session ? ` <button class="text" data-act="refresh">Check for new messages</button>` : ""}</p>
    ${c.waiting ? `<p class="meta">${plural(c.waiting, "update")} ${on ? `will arrive with your next message in ${esc(c.source)}.` : `not in ${esc(c.source)} yet. <button class="text" data-act="open-connect">Connect ${esc(c.source)}</button>`}</p>` : ""}</div>`;
}

function rowView(r, cur) {
  const names = S.pair.map((id) => conv(id).title), on = r.ids.map((i) => S.picks.has(i));
  const btn = (act, label, pressed, key, ink = "") => `<button class="act ${ink}" data-go="${act}" aria-pressed="${pressed}" title="${esc(label)} (${key})" aria-label="${esc(label)}">${ICON[act]}</button>`;
  const cells = r.clash ? [0, 1].map((s) => cell(mem(r.ids[s]), s, [r.clash.a_value, r.clash.b_value][s], r)) : r.side ? [lands(r), cell(r.m, 1, "", r)] : [cell(r.m, 0, "", r), lands(r)];
  const go = r.clash ? (on[0] && on[1] ? "both" : on[0] ? "right" : on[1] ? "left" : "") : on[0] ? (r.side ? "left" : "right") : "";
  const keepable = r.clash || r.m.there.length;
  const acts = [
    (r.clash || r.side === 1) && btn("left", `Bring to ${names[0]}`, go === "left", "←", "b"),
    keepable && btn("both", r.clash ? "Both stand, in both chats" : "Keep both", r.clash ? go === "both" : !!go && S.keep.has(r.m.id), "B", "both"),
    (r.clash || r.side === 0) && btn("right", `Bring to ${names[1]}`, go === "right", "→", "a"),
    btn("out", r.out ? "Put back" : r.clash ? "Leave them different" : "Leave out", !!r.out, "X"),
  ].filter(Boolean).join("");
  return `<li class="row ${r.clash ? "clash" : ""} ${go ? "go-" + go : ""} ${S.animate ? "drawn" : ""}" data-row="${esc(r.key)}" tabindex="${cur ? 0 : -1}">
    <div class="cell ${r.clash || r.side === 0 ? "a" : "land"}" data-name="${esc(short(names[0], 60))}">${cells[0]}</div>
    <div class="gap"><span class="wire" aria-hidden="true"></span><div class="acts">${acts}</div></div>
    <div class="cell ${r.clash || r.side === 1 ? "b" : "land"}" data-name="${esc(short(names[1], 60))}">${cells[1]}</div>
    ${r.clash && r.clash.before ? `<p class="before">Before the split: ${esc(r.clash.before)}</p>` : ""}
    ${S.opened === r.key ? `<div class="source">${S.source ?? ""}</div>` : ""}</li>`;
}

function cell(m, side, value, r) {
  const loses = r.clash && S.picks.has(r.ids[1 - side]) && !S.picks.has(m.id);
  const missing = S.picks.has(m.id) && m.relies.filter((x) => !S.picks.has(x.id));
  return `${value ? `<strong>${loses ? `<s>${esc(value)}</s>` : esc(value)}</strong>` : ""}<p class="claim">${esc(m.text)}</p>
    <p class="meta"><button class="text" data-act="peek" data-row-key="${esc(r.key)}" data-mem="${m.id}" aria-expanded="${S.opened === r.key}">Message ${m.seq}</button>${m.via ? `, brought from ${esc(m.via)}` : `, ${KIND[m.kind].toLowerCase()}`}${r.clash && r.clash.before ? "" : m.was.map((w) => `. Was: <s>${esc(w)}</s>`).join("")}</p>
    ${m.unsure ? `<p class="flag">${UNSURE[m.unsure]}</p>` : m.agreed ? `<p class="meta">The AI proposed this. You agreed in message ${m.agreed.seq}: “${esc(short(m.agreed.quote, 80))}”</p>` : ""}
    ${m.relies.length ? `<p class="${missing.length ? "flag" : "meta"}" title="${((w) => !w ? "The model linked these two" : LEAN.test(w) ? `This one opens with “${esc(w)}”, right after that decision` : `“${esc(w)}” first comes up there`)((missing[0] ?? m.relies[0]).word)}" ${missing.length ? `data-tour="relies"` : ""}>Relies on “${esc(short((missing[0] ?? m.relies[0]).text, 80))}”${missing.length ? ` <button class="text" data-act="bring-too" data-mem="${m.id}">Bring ${missing.length > 1 ? `these ${missing.length}` : "it"} too</button>` : ""}</p>` : ""}`;
}

// The receiving side of a decision: what stands there now, and what it becomes.
function lands(r) {
  const on = S.picks.has(r.m.id), keep = S.keep.has(r.m.id), old = r.m.there;
  if (!on) return old.length ? `${old.map((t) => `<p class="claim">${esc(t.text)}</p>`).join("")}<p class="meta">Stands here now</p>` : `<p class="meta">Nothing on this here</p>`;
  return `${old.map((t) => `<p class="claim">${keep ? esc(t.text) : `<s>${esc(t.text)}</s>`}</p>`).join("")}<p class="claim both arrives">${esc(r.m.text)}</p><p class="meta">${old.length ? (keep ? "Both stand here" : "Replaces what stood here") : "New here"}</p>`;
}

function dockView(live) {
  const us = S.diff.updates, todo = live.filter((r) => !r.ids.some((i) => S.picks.has(i))).length;
  return `<div class="dock"><p>${us.map((u) => `<b>${u.items.length} into ${esc(short(u.into_title, 40))}</b>`).join(" ") || "Nothing picked yet."}</p>${todo ? `<p class="soft">${todo} not picked</p>` : ""}
    <p class="soft keys"><kbd>↑</kbd><kbd>↓</kbd> move <kbd>←</kbd><kbd>→</kbd> bring <kbd>X</kbd> leave out <kbd>Enter</kbd> source</p>
    <button class="fill" data-act="preview-bring" data-k="preview" data-tour="preview" ${us.length ? "" : "disabled"}>Preview the merge</button></div>`;
}

const planDiff = (u) => `<ul class="plandiff">${u.plan.map((l) => `<li class="${l.change || "same"}">${l.change === "out" ? `<s>${esc(l.text)}</s>` : esc(l.text)}</li>`).join("")}</ul>`;

/* ---------- review: two separate chats, collected into a context ---------- */
function chatColumn(side) {
  const ink = INK[side], c = conv(S.pair[side]);
  if (!c) return `<section class="chat ${ink}"><h2>Add a second chat</h2><p class="summary">Add another conversation, or branch this one: open it, and choose “Branch from here” at a message.</p><div class="bar"><button class="line" data-act="open-import">Add chats</button>${pair().length ? `<button class="line" data-act="read" data-id="${pair()[0]}">Open this chat</button>` : ""}</div></section>`;
  const topics = new Map(), inside = new Set(S.prev.inside), shared = new Set(S.prev.shared);
  const note = (m) => (inside.has(m.id) ? ", already merged" : shared.has(m.id) ? ", in both chats" : "") + (m.via ? `, brought from ${esc(m.via)}` : "");
  for (const m of c.memories) topics.set(m.topic, [...(topics.get(m.topic) ?? []), m]);
  return `<section class="chat ${ink}" aria-label="${side ? "Right" : "Left"} chat"><div class="who ${ink}"><div class="name" title="${esc(c.title)}"><h2>${esc(c.title)}</h2><select data-side="${side}" data-k="side${side}" aria-label="${side ? "Right" : "Left"} chat">${options(c.id, S.pair[1 - side])}</select></div></div>
    <p class="summary">${esc(c.summary)}</p>
    <div class="tools"><button class="text" data-act="read" data-id="${c.id}">Read the chat</button>${c.session ? `<button class="text" data-act="refresh">Check for new messages</button>` : ""}
      ${S.data.reader ? `<button class="text" data-act="ask-model" data-id="${c.id}">${c.reader === S.data.reader.id ? "Read again" : "Read"} with ${esc(S.data.reader.name)}</button>` : ""}</div>
    ${[...topics].map(([t, ms]) => {
      const free = ms.filter((m) => !inside.has(m.id)), on = free.filter((m) => S.picks.has(m.id)).length;
      return `<div class="topic"><label><input type="checkbox" data-topic="${esc(t)}" data-side="${side}" data-k="${side}t${esc(t)}" ${free.length && on === free.length ? "checked" : ""} ${on && on < free.length ? "data-mixed" : ""} ${free.length ? "" : "disabled"}><span>${esc(t)}</span><span class="quiet">${on} of ${ms.length}</span></label>
        <ul>${ms.map((m) => `<li class="mem"><input type="checkbox" id="${side}${m.id}" data-mem="${m.id}" data-k="${side}m${m.id}" ${S.picks.has(m.id) || inside.has(m.id) ? "checked" : ""} ${inside.has(m.id) ? "disabled" : ""}>
          <div><label for="${side}${m.id}">${esc(m.text)}</label><p class="meta">${KIND[m.kind]}, <button class="text" data-act="source" data-id="${m.conversation_id}" data-msg="${m.message_id}" data-quote="${esc(m.quote)}">message ${m.seq}</button>${note(m)}</p>${UNSURE[m.unsure] && m.unsure !== "question" ? `<p class="flag">${UNSURE[m.unsure]}</p>` : ""}</div></li>`).join("")}</ul></div>`;
    }).join("") || `<p class="quiet">No decisions found.${S.data.reader ? ` ${esc(S.data.reader.name)} may find some the offline reader missed.` : ""}</p>`}
  </section>`;
}

const from = (s) => `<button class="text" data-act="source" data-id="${s.conversation}" data-msg="${s.message_id}" data-quote="${esc(s.quote)}">${esc(s.title)}, message ${s.message}</button>`;
const fromMemory = (m) => from({ conversation: m.conversation_id, message_id: m.message_id, quote: m.quote, title: m.title, message: m.seq });

function clashView(c) {
  const side = (key, f, value) => `<button class="pick ${inkOf(f.sources)}" data-choose="${key}" data-key="${esc(c.key)}" data-k="${key}${esc(c.key)}" aria-pressed="${c.choice === key}"><strong>${esc(value || f.text)}</strong><span>${esc(f.text)}</span><span class="quiet">${f.inside ? "Already in this context" : esc(f.sources[0].title)}</span></button>`;
  return `<li class="versusrow ${c.choice ? "settled" : ""} ${c.choice === "both" ? "keepboth" : ""}"><p>${esc(c.reason)}</p>
    <div class="versus">${side("a", c.left, c.a_value)}${side("b", c.right, c.b_value)}</div>
    <button class="text" data-choose="both" data-key="${esc(c.key)}" data-k="both${esc(c.key)}" aria-pressed="${c.choice === "both"}">${c.choice === "both" ? "Keeping both, marked as differing" : "Both can stand"}</button></li>`;
}

function itemView(i) {
  const fresh = S.animate && !S.shown.has(i.id);
  return `<li class="item ${inkOf(i.sources)} ${fresh ? "new" : ""}"><p>${esc(i.text)}</p>
    <p class="meta">${KIND[i.kind]}, from ${i.sources.map(from).join(" and ")}</p>
    ${i.set_aside.map((x) => `<p class="meta">Set aside: <s>${esc(x.text)}</s></p>`).join("")}
    ${i.stands_with.map((x) => `<p class="meta">Kept alongside: ${esc(x)}</p>`).join("")}</li>`;
}

function collectView() {
  const p = S.prev, inside = new Set(head().state.map((i) => i.id)), changed = new Set(p.changed);
  const going = p.items.filter((i) => !inside.has(i.id) || changed.has(i.id)), rest = p.items.filter((i) => inside.has(i.id) && !changed.has(i.id));
  const pending = p.added.length + p.changed.length + p.removed.length;
  const waiting = new Set(p.conflicts.filter((c) => !c.choice).flatMap((c) => [c.a, c.b]));
  const sure = going.filter((i) => !waiting.has(i.id));
  const html = `<div class="bench">${chatColumn(0)}
    <section class="sheet" aria-label="Merged context"><header><h2>${esc(context().title)}</h2></header>
      ${!pending && !rest.length && !p.conflicts.length ? `<p class="lede">${related() ? "Tick decisions from either branch to collect them in a context of their own." : "These chats do not share a beginning, so what you tick is collected here."} Nothing is saved until you approve it.</p>
        ${S.data.reader && pair().length === 2 ? `<p><button class="text" data-act="ask-cross">Look for more contradictions with ${esc(S.data.reader.name)}</button></p>` : ""}` : ""}
      ${p.conflicts.length ? `<div class="block"><h3>${p.open.length ? plural(p.open.length, "contradiction") + " to settle" : "Contradictions settled"}</h3>${p.circular ? `<p>These choices go round in a circle. Change one of them.</p>` : ""}<ul>${p.conflicts.map(clashView).join("")}</ul></div>` : ""}
      ${sure.length ? `<div class="block"><h3>Going in</h3><ul>${sure.map(itemView).join("")}</ul></div>` : ""}
      ${p.removed.length ? `<div class="block"><h3>Coming out</h3><ul>${p.removed.map((t) => `<li class="item"><s>${esc(t)}</s></li>`).join("")}</ul></div>` : ""}
      ${rest.length ? `<div class="block"><h3>Already in this context</h3><ul>${rest.map(itemView).join("")}</ul></div>` : ""}
      ${related() ? `<p class="aside"><button class="text" data-act="apart">Compare as branches instead</button></p>` : ""}
      <div class="dock"><p>${dockText(p, pending)}</p>${pending || p.open.length ? `<button class="fill" data-act="preview" data-k="preview" ${p.open.length || p.circular ? "disabled" : ""}>Preview the merge</button>` : rest.length ? `<button class="fill" data-act="open-export" data-id="${head().id}">Export</button>` : `<button class="fill" disabled>Preview the merge</button>`}</div>
    </section>${chatColumn(1)}</div>`;
  S.shown = new Set(sure.concat(rest).map((i) => i.id));
  S.animate = false;
  return html;
}

function dockText(p, pending) {
  if (p.open.length) return `Settle ${plural(p.open.length, "contradiction")} to continue.`;
  if (pending) return `${[p.added.length && plural(p.added.length, "decision") + " in", p.changed.length && p.changed.length + " updated", p.removed.length && p.removed.length + " out"].filter(Boolean).join(", ")}.`;
  return p.items.length ? `${plural(p.items.length, "decision")} in this context.` : "Nothing picked yet.";
}

/* ---------- bisect ---------- */
const placeOf = (x) => (x.via ? `Message ${x.at}, brought from ${fromMemory(x)}` : `<button class="text" data-act="source" data-id="${S.chat}" data-msg="${x.message_id}" data-quote="${esc(x.quote)}">Message ${x.at}</button>`);
const trailView = (t) => `<li class="trail" id="t${t.at(-1).id}" tabindex="-1"><ol>${t.map((x, i) => `<li>${x.short ? `<strong>${i < t.length - 1 ? `<s>${esc(x.short)}</s>` : esc(x.short)}</strong>` : ""}<p>${x.short || i === t.length - 1 ? esc(x.text) : `<s>${esc(x.text)}</s>`}</p><p class="meta">${placeOf(x)}</p></li>`).join("")}</ol></li>`;
const planView = (ts) => `<ul>${ts.map((t) => `<li class="item"><p>${esc(t.at(-1).text)}</p>${t.length > 1 ? `<p class="meta">Before: <s>${esc(t.at(-2).text)}</s></p>` : ""}<p class="meta">${placeOf(t.at(-1))}</p></li>`).join("")}</ul>`;

function bisectView() {
  const b = S.bis, c = conv(S.chat), on = S.asked.length > 0;
  const picker = `<div class="bar"><select id="chat" data-k="chat" aria-label="Chat to search">${options(S.chat)}</select></div>`;
  const page = (html) => `<section class="page bisect ${inkFor(S.chat)}">${html}</section>`;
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
      <div class="bar">${b.previous ? `<button class="fill" data-act="open-branch" data-id="${S.chat}" data-msg="${b.previous}" data-seq="${b.at - 1}" data-next="review" data-title="${esc(`${short(c.title, 150)} without message ${b.at}`)}">Branch from message ${b.at - 1}</button>` : ""}<button class="line" data-act="source" data-id="${S.chat}" data-msg="${b.message}">Read message ${b.at}</button>${back}</div>
      <div class="block"><h3>What it changed</h3><ul>${b.changes.map(trailView).join("")}</ul></div>`);
  const known = b.good ? b.steps[b.good - 1] : 0, fresh = b.plan.filter((t) => t.at(-1).at > known), old = b.plan.filter((t) => t.at(-1).at <= known);
  return page(`${strip}<h2 id="q">Was the plan still right after message ${b.at}?</h2>
      <div class="bar"><button class="line" data-act="bisect-answer" data-right="1" data-k="right" aria-describedby="q">Still right</button><button class="line" data-act="bisect-answer" data-k="wrong" aria-describedby="q">Already wrong</button>${back}<span class="quiet">Up to ${plural(b.left, "question")} left</span></div>
      <div class="block"><h3>${known ? `New since message ${known}` : "The plan at that point"}</h3>${planView(fresh)}</div>
      ${old.length ? `<div class="block"><h3>Unchanged since message ${known}</h3>${planView(old)}</div>` : ""}`);
}

/* ---------- history ---------- */
function historyView() {
  const es = S.data.history, c = context();
  const line = (i, e) => `<li><p>${esc(i.memory.text)}</p><p class="meta">From ${fromMemory(i.memory)}${i.replaces.map((r) => `. Replaced: <s>${esc(r.text)}</s>`).join("")}${(i.missing ?? []).map((t) => `. Relies on something left out: ${esc(t)}`).join("")}${i.unsure ? `. ${UNSURE[i.unsure]}` : ""}</p></li>`;
  const title = { merge: (e) => `${plural(e.items.length, "decision")} into ${esc(e.into_title)}`, undo: (e) => `Undone: ${plural(e.items.length, "decision")} into ${esc(e.into_title)}`, "left out": (e) => `Left out of ${esc(e.into_title)}` };
  const state = (e) => (e.kind !== "merge" ? "" : e.undone ? ", undone later" : conv(e.into_id)?.session ? (e.delivered ? ", delivered to the live session" : ", waiting for your next message there") : "");
  return `<section class="page"><h2>History</h2>
    ${es.length ? `<ol>${es.map((e) => `<li class="event ${e.kind.replace(" ", "")} ${e.undone ? "undone" : ""}"><div><h3>${title[e.kind](e)}</h3><p class="meta">From ${esc(e.from_title)}, ${when(e.created)}${state(e)}</p>${e.kind === "undo" ? "" : `<ul>${e.items.map((i) => line(i, e)).join("")}</ul>`}</div>
      <div class="acts">${e.can_undo ? `<button class="line small" data-act="undo-bring" data-id="${e.into_id}" data-msg="${e.message_id}">Undo</button>` : e.kind === "left out" ? `<button class="text" data-act="put-back" data-mem="${e.items[0].memory.id}" data-from="${e.from_id}" data-into="${e.into_id}">Put back</button>` : ""}</div></li>`).join("")}</ol>` : `<p class="lede">Every merge, undo and decision you leave out is listed here, with its sources.</p>`}
    ${c ? `<div class="block"><h3>${esc(c.title)}</h3><p class="meta">Versions of the context you collect from separate chats</p>
    <div class="bar">${S.data.contexts.length > 1 ? `<select id="ctx" aria-label="Context">${S.data.contexts.map((x) => `<option value="${x.id}" ${x.id === c.id ? "selected" : ""}>${esc(x.title)}</option>`).join("")}</select>` : ""}
      <button class="line" data-act="open-export" data-id="${head().id}">Export</button><button class="line" data-act="open-checkpoint">Save a checkpoint</button><button class="line" data-act="open-context">New context</button></div>
    <ol>${[...c.commits].reverse().map((k) => `<li class="event"><div><h3>${esc(k.label)}</h3><p class="meta">${when(k.created)}, ${plural(k.state.length, "decision")}${k.sources.length ? `, from ${k.sources.map((id) => esc(conv(id)?.title ?? "a deleted chat")).join(" and ")}` : ""}</p></div>
      <div class="acts">${k.id === head().id ? "<span>Current</span>" : `<button class="text" data-act="rollback" data-id="${k.id}">Roll back to this</button>`}<button class="text" data-act="commit" data-id="${k.id}">View</button></div></li>`).join("")}</ol></div>` : ""}</section>`;
}
