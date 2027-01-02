// The dashboard page. HTML, CSS and SVG with no scripts, built from the local files.
// Its links run TurnKeeper commands: settings, past chats and the Organization tab.
const path = require('path');
const { coach } = require('./coach');
const { charts, escape, change } = require('./charts');
const { orgPage } = require('./orgview');

const short = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`);
const sum = (rows, key) => rows.reduce((total, row) => total + (Number(row[key]) || 0), 0);
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
// Chats started without a folder run in a throwaway one whose name means nothing.
const folder = (project) => {
  const name = path.basename(String(project || ''));
  return name.startsWith('scratch-') ? 'No folder' : name;
};
// A cost that is nothing but unknown, as for Codex, shows as a dash.
const money = (value, partial) => (partial && !Number(value) ? '—'
  : `$${(Number(value) || 0).toFixed(2)}${partial ? '+' : ''}`);
const two = (n) => String(n).padStart(2, '0');
const dayKey = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
const daysAgo = (now, n) => dayKey(new Date(now.getFullYear(), now.getMonth(), now.getDate() - n));
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const dayName = (key) => `${MONTHS[Number(key.slice(5, 7)) - 1]} ${Number(key.slice(8, 10))}`;
const TOOLS = { claude: 'Claude Code', copilot: 'Copilot', codex: 'Codex' };
const total = (tools) => Object.values(tools || {}).reduce((a, b) => a + b, 0);

function when(updated, now) {
  const text = String(updated || '');
  if (!text) return '';
  const day = text.slice(0, 10);
  const label = day === daysAgo(now, 0) ? 'Today' : day === daysAgo(now, 1) ? 'Yesterday' : dayName(day);
  return `${label}, ${text.slice(11, 16)}`;
}

// How close a number is to its limit: a class for the color and words for everyone.
function level(used, limit, reached) {
  const share = limit > 0 ? used / limit : 0;
  if (reached || share >= 1) return ['full', '■ Limit reached'];
  if (share >= 0.8) return ['near', '▲ Almost there'];
  return limit > 0 ? ['ok', '● On track'] : ['off', 'No limit set'];
}

const bar = (used, limit, state) => `<div class="track"><div class="fill ${state}" `
  + `style="width:${limit > 0 ? Math.min(100, (100 * used) / limit) : 0}%"></div></div>`;

// One block per turn, so what is left can be counted at a glance.
function pips(used, limit) {
  if (!(limit > 0) || limit > 40) return bar(used, limit, 'ok');
  return `<div class="pips" aria-hidden="true">${Array.from({ length: limit }, (_, i) => `<i class="${i < used ? 'used' : ''}"></i>`).join('')}</div>`;
}

// How much history the chat carries, against the size where something happens.
function contextMeter(chat, limits) {
  const context = Number(chat.detail && chat.detail.context) || 0;
  const compact = Number(limits.autoCompact) > 0 && chat.tool !== 'copilot';
  const mark = compact ? Math.max(100000, Number(limits.autoCompact)) : Number(limits.contextWarn) || 0;
  if (!context || !mark) return '';
  const [state] = level(context, mark);
  return `<div class="meter ${state}"><div class="head"><span>Chat memory (context)</span><span><b>${short(context)}</b> `
    + `<span class="muted">tokens, ${compact ? 'auto-compacts near' : 'warning at'} ${short(mark)}</span></span></div>`
    + `${bar(context, mark, state)}</div>`;
}

// A project's own limits replace the usual ones, closest folder first.
function limitsFor(chat, limits) {
  const project = String((chat && chat.project) || '');
  const [, own] = Object.entries(limits.projectLimits || {})
    .filter(([key]) => project === key || project.startsWith(key + path.sep))
    .sort((a, b) => b[0].length - a[0].length)[0] || [];
  return { ...limits, ...own };
}

// The latest chat: what is left, and what to do about it.
function hero(chat, limits, now) {
  if (!chat) {
    return '<section class="card hero"><h2>No chats yet</h2>'
      + '<div class="muted">Send a prompt in a Claude Code, Codex or Copilot chat and it will show up here.</div></section>';
  }
  const { limit } = limitsFor(chat, limits);
  const used = Number(chat.turns) || 0;
  const [state, word] = level(used, limit, Boolean(chat.blocked));
  const left = Math.max(0, limit - used);
  let headline = `${plural(used, 'turn')} so far`;
  let advice = 'No turn limit is set.';
  if (state === 'full') [headline, advice] = ['This chat is full', 'Start a new chat and attach the handoff file.'];
  else if (limit > 0) {
    headline = `${plural(left, 'turn')} left in this chat`;
    advice = state === 'near' ? 'Wrap up soon, then continue in a new chat.' : 'You have room to keep going.';
  }
  const facts = [folder(chat.project), TOOLS[chat.tool] || chat.tool, when(chat.updated, now),
    chat.tokens ? `${short(chat.tokens)} tokens` : '', chat.tokens && (chat.cost || !chat.costPartial) ? `about ${money(chat.cost, chat.costPartial)}` : ''];
  return `<section class="card hero ${state}">
<div class="head"><span class="eyebrow">Latest chat</span><span class="badge">${word}</span></div>
<h2>${headline}</h2><div>${advice}</div>
${pips(state === 'full' && limit > 0 ? limit : used, limit)}
<div class="muted">${used}${limit > 0 ? ` of ${limit}` : ''} turns used</div>
${contextMeter(chat, limits)}
<div class="chips">${facts.filter(Boolean).map((f) => `<span>${escape(f)}</span>`).join('')}</div>
</section>`;
}

// The habits that cost the most, each with one thing to do.
function actions(chats) {
  const { measured, findings } = coach(chats);
  const cards = findings.slice(0, 4).map((item, i) => '<div class="card action">'
    + `<div class="head"><span class="rank">${i + 1}</span><b>${escape(item.cost)}</b></div>`
    + `<h3>${escape(item.action)}</h3><div>${escape(item.tip)}</div>`
    + `<div class="muted">${escape(item.title)}: ${escape(item.seen)}</div></div>`).join('');
  if (!cards) {
    return `<h4>Do this next</h4><div class="muted">${measured ? 'Nothing stands out in your recorded chats.'
      : 'Token details appear after your next reply.'}</div>`;
  }
  return `<h4>Do this next</h4><div class="actions">${cards}</div><div class="muted note">From ${plural(measured, 'chat')}. `
    + 'Amounts are estimates at list prices. They can overlap, and not all of it is avoidable.</div>';
}

// Tiny columns under a number: the last 14 days.
function spark(values) {
  const max = Math.max(...values);
  if (!max) return '';
  return `<div class="spark" title="Turns per day, last 14 days">${values.map((v) => `<i style="height:${Math.max(6, (100 * v) / max)}%"></i>`).join('')}</div>`;
}

const stat = (label, value, note, extra = '') => `<div class="card stat"><div class="muted">${escape(label)}</div>`
  + `<div class="big">${escape(value)}</div>${extra}<div class="muted">${escape(note)}</div></div>`;

// One column per calendar day, stacked by tool, so quiet days show as gaps.
function activity(days, now) {
  const keys = Array.from({ length: 14 }, (_, i) => daysAgo(now, 13 - i));
  const max = Math.max(1, ...keys.map((key) => total(days[key])));
  const cols = keys.map((key) => {
    const tools = days[key] || {};
    const value = total(tools);
    const parts = Object.keys(TOOLS).filter((t) => tools[t]);
    const tip = `${dayName(key)}: ${plural(value, 'turn')}${parts.length ? ` (${parts.map((t) => `${TOOLS[t]} ${tools[t]}`).join(', ')})` : ''}`;
    return `<div class="col" title="${escape(tip)}"><div class="stem"><span class="val">${value || ''}</span>`
      + parts.slice().reverse().map((t) => `<i class="${t}" style="height:${(82 * tools[t]) / max}%"></i>`).join('')
      + `</div><span class="muted">${Number(key.slice(8, 10))}</span></div>`;
  }).join('');
  return `<section class="card"><div class="head"><h3>Activity</h3><div class="legend">`
    + Object.entries(TOOLS).map(([t, name]) => `<span><i class="${t}"></i>${name}</span>`).join('')
    + `</div></div><div class="chart">${cols}</div>`
    + `<div class="muted">Turns per day, ${dayName(keys[0])} to today. Hover a day for details.</div></section>`;
}

function projects(chats) {
  const turns = new Map();
  for (const chat of chats) turns.set(folder(chat.project), (turns.get(folder(chat.project)) || 0) + (Number(chat.turns) || 0));
  const rows = [...turns].sort((a, b) => b[1] - a[1]).slice(0, 5);
  const max = Math.max(1, ...rows.map(([, value]) => value));
  return '<section class="card"><div class="head"><h3>Top projects</h3><span class="muted">turns</span></div>'
    + (rows.length ? rows.map(([name, value]) => `<div class="project"><div class="head"><span>${escape(name)}</span>`
      + `<b>${value}</b></div>${bar(value, max, 'ok')}</div>`).join('') : '<div class="muted">Nothing yet.</div>')
    + '</section>';
}

// What the latest Copilot request was made of, as VS Code reported it.
function contextParts(chats) {
  const chat = chats.find((c) => c.detail && c.detail.breakdown && c.detail.breakdown.length);
  if (!chat) return '';
  return '<section class="card list"><div class="head"><h3>What fills your Copilot context</h3>'
    + `<span class="muted">latest request, ${escape(folder(chat.project))}</span></div>`
    + chat.detail.breakdown.map(([name, percent]) => `<div class="project"><div class="head"><span>${escape(name)}</span>`
      + `<b>${Number(percent) || 0}%</b></div>${bar(Number(percent) || 0, 100, 'ok')}</div>`).join('')
    + '</section>';
}

// What starting fresh and compacting kept from being read again. Claude Code only.
function savings(chats) {
  const compacted = chats.reduce((a, chat) => a + (Number(chat.detail && chat.detail.compactSaved) || 0), 0);
  const fresh = sum(chats, 'freshSaved');
  if (!(compacted > 0 || fresh > 0)) return '';
  return `<div class="stats">${stat('Saved by new chats', money(fresh), 'From a handoff, not the old chat')}`
    + `${stat('Saved by compacting', money(compacted), 'Smaller context on later replies')}</div>`
    + '<div class="muted note">Rough estimate at list prices: history that was not read again. '
    + 'It leaves out the cost of writing summaries. Claude Code only.</div>';
}

// Past chats that can be picked up again.
function handoffs(chats, now) {
  const rows = chats.filter((chat) => chat.id && chat.handoff && !chat.gone && !chat.imported).slice(0, 10)
    .map((chat) => `<tr><td><b>${escape(folder(chat.project))}</b></td><td>${escape(when(chat.updated, now))}</td>`
      + `<td>${escape(TOOLS[chat.tool] || chat.tool || '')}</td><td>${plural(Number(chat.turns) || 0, 'turn')}</td>`
      + `<td><a href="command:turnkeeper.continueFrom?${encodeURIComponent(JSON.stringify([chat.id])).replace(/'/g, '%27')}">`
      + 'Continue from this one</a></td></tr>').join('');
  return rows ? '<section class="card list"><div class="head"><h3>Handoffs</h3>'
    + '<span class="muted">opens a new chat, you press send</span></div>'
    + `<div class="scroll"><table>${rows}</table></div></section>` : '';
}

// The newest tool calls first, as the hooks logged them.
function toolCalls(calls, now) {
  const rows = calls.slice(-100).reverse().map((call) => `<tr><td>${escape(when(call.time, now))}`
    + `:${escape(String(call.time || '').slice(17, 19))}</td><td><b>${escape(call.tool || '')}</b></td>`
    + `<td class="target" title="${escape(call.target || '')}">${escape(call.target || '—')}</td>`
    + `<td>${escape(folder(call.project))}</td><td>${escape(TOOLS[call.agent] || call.agent || '')}</td></tr>`).join('');
  return '<section class="card list"><div class="head"><h3>Tool calls</h3>'
    + `<span class="muted">${rows ? `newest first, last ${Math.min(100, calls.length)}` : 'live'}</span></div>`
    + (rows ? '<div class="scroll calls"><table><tr><th>Time</th><th>Tool</th><th>Working on</th><th>Project</th>'
      + `<th>Agent</th></tr>${rows}</table></div>`
      : '<div class="muted">Each tool call appears here as an agent makes it.</div>')
    + '</section>';
}

// Plan limits as Claude Code or Codex last reported them. A window that has reset is dropped.
function planLimits(plan, now, agent = 'Claude') {
  const rows = [['five_hour', '5-hour limit'], ['seven_day', '7-day limit']].map(([key, name]) => {
    const item = plan && plan[key];
    if (!item || item.used_percentage == null || !(item.resets_at * 1000 > now.getTime())) return '';
    const used = Math.round(Number(item.used_percentage) || 0);
    const reset = new Date(item.resets_at * 1000);
    return `<div class="project"><div class="head"><span>${name}</span><b>${used}%</b></div>`
      + `${bar(used, 100, level(used, 100)[0])}<div class="muted">Resets ${dayName(dayKey(reset))}, `
      + `${two(reset.getHours())}:${two(reset.getMinutes())}</div></div>`;
  }).join('');
  return rows ? `<section class="card list"><div class="head"><h3>${agent} plan limits</h3>`
    + `<span class="muted">as last reported</span></div>${rows}</section>` : '';
}

// Two tabs. There are no scripts, so choosing one runs a command that redraws the page.
const tabs = (current) => `<nav class="tabs">${[['mine', 'My usage'], ['org', 'Organization (experimental)']].map(([key, name]) =>
  `<a class="${key === current ? 'on' : ''}" href="command:turnkeeper.showTab?${encodeURIComponent(JSON.stringify([key]))}">${name}</a>`).join('')}</nav>`;

function render(usage, sessions, limits, now = new Date(), plan = {}, calls = [], codexPlan = {}, view = {}) {
  const tab = view.tab === 'org' ? 'org' : 'mine';
  const chats = Object.entries(sessions).map(([id, chat]) => ({ id, ...chat }))
    .sort((a, b) => String(b.updated).localeCompare(String(a.updated)));
  // Live counts plus turns imported from older chats.
  const days = { ...usage.days };
  for (const [key, tools] of Object.entries(usage.imported || {})) {
    days[key] = { ...days[key] };
    for (const [tool, count] of Object.entries(tools)) days[key][tool] = (days[key][tool] || 0) + count;
  }
  const allTurns = (usage.total || 0) + Object.values(usage.imported || {}).reduce((a, tools) => a + total(tools), 0);
  const span = (from) => Array.from({ length: 7 }, (_, i) => total(days[daysAgo(now, from + i)])).reduce((a, b) => a + b, 0);
  const today = total(days[daysAgo(now, 0)]);
  const week = span(0);
  const before = span(7);
  const trend = !before ? 'No turns the week before'
    : week === before ? 'Same as the week before' : `${change(week, before)} on the week before`;
  const recent = Array.from({ length: 14 }, (_, i) => total(days[daysAgo(now, 13 - i)]));
  const drawn = charts({ days }, chats, limits, now);
  const [todayState] = level(today, limits.dailyWarn);
  const blocked = chats.filter((chat) => chat.blocked).length;
  const month = dayKey(now).slice(0, 7);
  const spent = chats.flatMap((chat) => Object.entries((chat.detail && chat.detail.days) || {}))
    .reduce((a, [day, values]) => a + (day.startsWith(month) ? Number(values[1]) || 0 : 0), 0);
  const budget = Number(limits.monthlyBudget) || 0;

  const table = chats.slice(0, 10).map((chat) => {
    const used = Number(chat.turns) || 0;
    const { limit } = limitsFor(chat, limits);
    const [state, word] = level(used, limit, Boolean(chat.blocked));
    return `<tr><td><b>${escape(folder(chat.project))}</b><div class="muted">${escape(when(chat.updated, now))}</div></td>`
      + `<td>${escape(TOOLS[chat.tool] || chat.tool || '')}</td>`
      + `<td class="turns"><span>${used}</span>${bar(used, limit, state)}</td>`
      + `<td class="num">${escape(chat.tokens ? short(chat.tokens) : '—')}</td>`
      + `<td class="num">${chat.tokens ? money(chat.cost, chat.costPartial) : '—'}</td>`
      + `<td><span class="badge ${state}">${state === 'off' ? 'Open' : word}</span></td></tr>`;
  }).join('');

  const rule = (name, value, text, meaning) => `<div class="rule"><div class="head"><span>${name}</span>`
    + `<b class="${value > 0 ? '' : 'muted'}">${value > 0 ? escape(text) : 'Off'}</b></div><div class="muted">${meaning}</div></div>`;

  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TurnKeeper Dashboard</title>
<style>
body{color-scheme:light;--claude:#257de0;--copilot:#f47230;--codex:#00b894;--c1:#257de0;--c2:#f47230;--c3:#00b894;--c4:#f2a600;--good:#1a8f4c;--warn:#b97a00;--bad:#d03b3b;
--line:var(--vscode-widget-border,#8883);--panel:var(--vscode-editorWidget-background,#f7f7f8);
font-family:var(--vscode-font-family,system-ui);font-size:13px;line-height:1.45;color:var(--vscode-foreground,#222);
max-width:920px;margin:0 auto;padding:24px 20px}
body.vscode-dark{color-scheme:dark;--claude:#338ced;--copilot:#e76624;--codex:#00a888;--c1:#338ced;--c2:#e76624;--c3:#00a888;--c4:#d28e05;--good:#3fbf77;--warn:#e0a52e;--bad:#f06a6a}
h1,h2,h3{margin:0} h1{font-size:22px} h2{font-size:22px;margin:6px 0 2px} h3{font-size:13px}
.muted{color:var(--vscode-descriptionForeground,#666);font-size:12px}
.head{display:flex;justify-content:space-between;align-items:center;gap:12px}
header{margin-bottom:18px}
.button{text-decoration:none;font-size:12px;padding:6px 14px;border-radius:6px;background:var(--vscode-button-background,#257de0);color:var(--vscode-button-foreground,#fff)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px;min-width:0}
.ok{--tone:var(--claude)} .near{--tone:var(--warn)} .full{--tone:var(--bad)} .off{--tone:var(--line)}
.hero{border-left:4px solid var(--tone);padding:20px} .hero.ok{--tone:var(--good)} .hero h2{font-size:28px}
.eyebrow,h4{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.08em;color:var(--vscode-descriptionForeground,#666)}
h4{margin:28px 0 0}
.pips{display:flex;gap:4px;margin:14px 0 4px} .pips i{flex:1;height:18px;border-radius:4px;background:var(--line)} .pips i.used{background:var(--tone)}
.hero>.track{margin:14px 0 4px} .meter{margin-top:14px} .meter .track{margin-top:4px}
.actions{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin-top:10px}
.action{display:flex;flex-direction:column;gap:6px}
.rank{display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;border-radius:50%;border:1px solid var(--c1);font-size:11px;font-weight:700}
.spark{display:flex;align-items:flex-end;gap:2px;height:24px;margin:4px 0} .spark i{flex:1;background:var(--c1);border-radius:1px}
.say{margin:6px 0 4px} .note{margin-top:8px}
.stack{display:flex;gap:2px;height:16px;margin:10px 0;border-radius:4px;overflow:hidden} .stack i{min-width:2px}
.part{margin-top:8px}
.calendar{display:flex;gap:8px;margin-top:6px;overflow-x:auto}
.weekdays{display:grid;grid-template-rows:repeat(7,16px);gap:3px;padding-top:18px;font-size:10px;line-height:16px}
.months{display:grid;grid-template-columns:repeat(13,16px);gap:3px;height:18px;font-size:10px;white-space:nowrap}
.scale{margin-top:4px} .worse{color:var(--bad)} .better{color:var(--good)}
.badge{display:inline-block;white-space:nowrap;font-size:11px;font-weight:600;padding:1px 9px;border-radius:10px;border:1px solid var(--tone)}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
.chips span{font-size:12px;padding:2px 10px;border-radius:10px;border:1px solid var(--line)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:10px 0 0}
.big{font-size:28px;font-weight:700;margin:2px 0}
.split{display:grid;grid-template-columns:minmax(0,2fr) minmax(0,1fr);gap:12px}
@media (max-width:640px){.split{grid-template-columns:minmax(0,1fr)}}
.legend{display:flex;gap:12px;font-size:12px}
.legend i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px}
i.claude{background:var(--claude)} i.copilot{background:var(--copilot)} i.codex{background:var(--codex)}
.chart{display:flex;gap:4px;height:160px;margin:8px 0}
.col{flex:1;display:flex;flex-direction:column;align-items:center;min-width:0;border-radius:6px}
.col:hover{background:var(--vscode-list-hoverBackground,#8881)}
.stem{flex:1;width:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;gap:2px;border-bottom:1px solid var(--line)}
.stem i{width:70%;max-width:24px;min-height:2px} .stem i:first-of-type{border-radius:4px 4px 0 0}
.val{font-size:11px}
.track{background:var(--line);border-radius:4px;height:6px;overflow:hidden}
.fill{height:6px;border-radius:4px;background:var(--tone)}
.project{margin-top:12px} .project span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.project .track{margin-top:4px}
section.list{margin-top:12px} h4+section.card,h4+.pair{margin-top:10px} .pair section.list{margin-top:0} .pair{margin-top:12px}
.scroll{overflow-x:auto} table{border-collapse:collapse;width:100%;margin-top:6px}
th,td{text-align:left;padding:8px;border-bottom:1px solid var(--line);white-space:nowrap}
tr:last-child td{border-bottom:0}
th{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.04em;color:var(--vscode-descriptionForeground,#666)}
.num{text-align:right;font-variant-numeric:tabular-nums}
.turns span{display:inline-block;width:28px;font-variant-numeric:tabular-nums} .turns .track{display:inline-block;width:80px;vertical-align:middle}
.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
.heatmap{display:grid;grid-template-rows:repeat(7,16px);grid-auto-flow:column;grid-auto-columns:16px;gap:3px;margin:0 0 10px}
.heatmap i,.legend i[class^=heat]{border-radius:2px;background:var(--c1)}
.legend i[class^=heat]{margin-right:3px}
.heatmap i.heat0,.legend i.heat0{background:var(--line)} i.heat1{opacity:.3} i.heat2{opacity:.5} i.heat3{opacity:.75}
.columns{display:flex;gap:2px;height:100px;margin:6px 0;border-bottom:1px solid var(--line)}
.columns div{flex:1;display:flex;align-items:flex-end;min-width:0}
.columns i{width:100%;background:var(--c1);border-radius:3px 3px 0 0;opacity:.6} .columns i.peak{opacity:1}
.columns div:hover,.heatmap i:hover{outline:1px solid var(--vscode-focusBorder,#888)}
summary{cursor:pointer}
.calls{max-height:280px;overflow:auto} td.target{max-width:320px;overflow:hidden;text-overflow:ellipsis;font-family:var(--vscode-editor-font-family,monospace)}
.key{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px}
.trend{width:100%;height:130px;margin-top:8px;display:block}
.trend polygon{fill:var(--c1);opacity:.14}
.trend polyline{fill:none;stroke:var(--c1);stroke-width:2;vector-effect:non-scaling-stroke}
.trend line{stroke:var(--line);stroke-width:1;vector-effect:non-scaling-stroke}
.trend .warnline{stroke:var(--warn);stroke-dasharray:4 4}
.tabs{display:flex;gap:4px;border-bottom:1px solid var(--line);margin-bottom:16px}
.tabs a{text-decoration:none;color:var(--vscode-descriptionForeground,#666);padding:6px 14px;border-bottom:2px solid transparent}
.tabs a.on{color:inherit;font-weight:600;border-bottom-color:var(--c1)}
.actionsbar{display:flex;gap:8px;justify-content:flex-end;margin-bottom:8px}
.people{max-height:520px;overflow:auto}
.rules{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:14px 24px;margin-top:12px}
</style>
</head>
<body>
<header class="head"><div><h1>TurnKeeper</h1><div class="muted">${tab === 'org' ? 'Claude Enterprise usage, from Anthropic' : 'Your usage on this computer'}</div></div>
<a class="button" href="command:turnkeeper.openSettings">Change limits</a></header>
${tabs(tab)}
${tab === 'org' ? orgPage(view.org) : `${hero(chats[0], limits, now)}
${actions(chats)}
<h4>How much</h4>
<div class="stats">
${stat('Turns today', today, limits.dailyWarn > 0 ? `Warning at ${limits.dailyWarn}` : 'No daily warning',
    limits.dailyWarn > 0 ? bar(today, limits.dailyWarn, todayState) : '')}
${stat('Last 7 days', week, trend, spark(recent))}
${stat('Tokens', short(sum(chats, 'tokens')), 'Chats on record')}
${stat('Estimated cost', money(sum(chats, 'cost')), 'Chats on record, not your bill')}
${stat('This month', money(spent), budget > 0 ? `Budget $${budget}` : 'No monthly budget',
    budget > 0 ? bar(spent, budget, level(spent, budget)[0]) : '')}
</div>
${planLimits(plan, now)}
${planLimits(codexPlan, now, 'Codex')}
<h4>When you work</h4>
${activity(days, now)}
${drawn.calendar}
<h4>Where it goes</h4>
${drawn.spend}
${drawn.daily}
<div class="pair">${projects(chats)}${drawn.tools}</div>
<h4>Keeping chats lean</h4>
${drawn.context}
${contextParts(chats)}
${drawn.habits}
${savings(chats)}
<h4>History</h4>
${handoffs(chats, now)}
<section class="card list"><div class="head"><h3>Recent chats</h3>
<span class="muted">${plural(chats.length, 'chat')} recorded · ${blocked} blocked · ${plural(allTurns, 'turn')} in total</span></div>
<div class="scroll"><table>
<tr><th>Project</th><th>Tool</th><th>Turns</th><th class="num">Tokens</th><th class="num">Cost</th><th>Status</th></tr>
${table}
</table></div></section>
${toolCalls(calls, now)}
<h4>Your settings</h4>
<section class="card list"><h3>Limits and warnings</h3><div class="rules">
${rule('Turns per chat', limits.limit, limits.limit, 'Blocks further prompts in that chat.')}
${rule('Warn at turn', limits.warnAt, limits.warnAt, 'Warns and asks for a handoff summary.')}
${rule('Context warning', limits.contextWarn, `${short(limits.contextWarn)} tokens`, 'Warns once. Claude Code and Codex.')}
${rule('Auto-compact', limits.autoCompact, `${short(limits.autoCompact)} tokens`, 'Compacts the chat near this size. Claude Code and Codex.')}
${rule('Cold cache check', limits.cacheWarn ? 1 : 0, 'On', 'Stops one prompt after the cache expires. Claude Code only.')}
${rule('Tokens per chat', limits.tokenLimit, short(limits.tokenLimit), 'Optional budget, off unless you set it. Claude Code and Codex.')}
${rule('Cost per chat', limits.costLimit, `$${limits.costLimit}`, 'Optional budget, off unless you set it. Claude Code only.')}
${rule('Monthly budget', limits.monthlyBudget, `$${limits.monthlyBudget}`, 'Warns at 80% and 100%.')}
${rule('Trim long output', limits.trimOutput, `${short(limits.trimOutput)} characters`, 'Shortens Bash output. Claude Code only.')}
${rule('Load last handoff', limits.autoHandoff ? 1 : 0, 'On', 'A new chat starts with the last summary. Claude Code and Codex.')}
${rule('Guide compaction', limits.compactGuide ? 1 : 0, 'On', 'Asks /compact to keep goals and decisions. Claude Code only.')}
${rule('Keep handoffs', limits.handoffDays, `${limits.handoffDays} days`, 'Older ones are deleted.')}
${rule('Reset on compact', limits.compactReset ? 1 : 0, 'On', 'Compacting restarts the turn count. Claude Code and Codex.')}
${rule('Project limits', Object.keys(limits.projectLimits || {}).length, `${Object.keys(limits.projectLimits || {}).length} set`, 'Replace these in the folders you chose.')}
${rule('Daily warning', limits.dailyWarn, `${limits.dailyWarn} turns`, 'Warns only.')}
${rule('Total warning', limits.totalWarn, `${limits.totalWarn} turns`, 'Warns only.')}
</div></section>`}
</body>
</html>`;
}

module.exports = { render, limitsFor };
