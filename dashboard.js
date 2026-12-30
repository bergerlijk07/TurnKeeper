// The dashboard page. HTML, CSS and SVG with no scripts, built from the local files.
// Its only links open Settings.
const path = require('path');
const { coach } = require('./coach');
const { charts, escape } = require('./charts');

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

// The latest chat: a ring that fills up, and a sentence saying what is left.
function hero(chat, limit, now) {
  if (!chat) {
    return '<section class="card hero"><div><h2>No chats yet</h2>'
      + '<div class="muted">Send a prompt in a Claude Code, Codex or Copilot chat and it will show up here.</div></div></section>';
  }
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
  const round = 2 * Math.PI * 52;
  const share = limit > 0 ? Math.min(1, state === 'full' ? 1 : used / limit) : 0;
  const facts = [folder(chat.project), TOOLS[chat.tool] || chat.tool, when(chat.updated, now),
    chat.tokens ? `${short(chat.tokens)} tokens` : '', chat.tokens && (chat.cost || !chat.costPartial) ? `about ${money(chat.cost, chat.costPartial)}` : ''];
  return `<section class="card hero ${state}">
<svg viewBox="0 0 120 120" width="128" height="128" role="img" aria-label="${used}${limit > 0 ? ` of ${limit}` : ''} turns used">
<circle class="rail" cx="60" cy="60" r="52"/>
<circle class="arc" cx="60" cy="60" r="52" stroke-dasharray="${(share * round).toFixed(1)} ${round.toFixed(1)}" transform="rotate(-90 60 60)"/>
<text x="60" y="62" class="num">${used}</text><text x="60" y="82" class="of">${limit > 0 ? `of ${limit}` : 'turns'}</text>
</svg>
<div><span class="badge">${word}</span><h2>${headline}</h2><div>${advice}</div>
<div class="chips">${facts.filter(Boolean).map((f) => `<span>${escape(f)}</span>`).join('')}</div></div>
</section>`;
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

function coaching(chats) {
  const { measured, findings } = coach(chats);
  const tips = findings.slice(0, 4).map((item) => `<div class="tip"><div class="head"><b>${escape(item.title)}</b>`
    + `<b>${escape(item.cost)}</b></div><div class="muted">${escape(item.seen)}</div>`
    + `<div>${escape(item.tip)}</div></div>`).join('');
  const empty = measured ? 'Nothing stands out in your recorded chats.'
    : 'Token details appear after your next reply.';
  return '<section class="card list"><div class="head"><h3>Where your tokens go</h3>'
    + `<span class="muted">from ${plural(measured, 'chat')}</span></div>`
    + (tips ? `${tips}<div class="muted">Amounts are estimates at list prices. They can overlap, `
      + 'and not all of it is avoidable.</div>' : `<div class="muted">${empty}</div>`)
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

function render(usage, sessions, limits, now = new Date(), plan = {}, calls = [], codexPlan = {}) {
  const chats = Object.values(sessions)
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
    : week === before ? 'Same as the week before'
      : `${week > before ? '↑' : '↓'} ${Math.abs(Math.round((100 * (week - before)) / before))}% on the week before`;
  const [todayState] = level(today, limits.dailyWarn);
  const blocked = chats.filter((chat) => chat.blocked).length;
  const month = dayKey(now).slice(0, 7);
  const spent = chats.flatMap((chat) => Object.entries((chat.detail && chat.detail.days) || {}))
    .reduce((a, [day, values]) => a + (day.startsWith(month) ? Number(values[1]) || 0 : 0), 0);
  const budget = Number(limits.monthlyBudget) || 0;

  const table = chats.slice(0, 10).map((chat) => {
    const used = Number(chat.turns) || 0;
    const [state, word] = level(used, limits.limit, Boolean(chat.blocked));
    return `<tr><td><b>${escape(folder(chat.project))}</b><div class="muted">${escape(when(chat.updated, now))}</div></td>`
      + `<td>${escape(TOOLS[chat.tool] || chat.tool || '')}</td>`
      + `<td class="turns"><span>${used}</span>${bar(used, limits.limit, state)}</td>`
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
body{--claude:#257de0;--copilot:#f47230;--codex:#00b894;--c1:#257de0;--c2:#f47230;--c3:#00b894;--c4:#f2a600;--good:#1a8f4c;--warn:#b97a00;--bad:#d03b3b;
--line:var(--vscode-widget-border,#8883);--panel:var(--vscode-editorWidget-background,#f7f7f8);
font-family:var(--vscode-font-family,system-ui);font-size:13px;line-height:1.45;color:var(--vscode-foreground,#222);
max-width:920px;margin:0 auto;padding:24px 20px}
body.vscode-dark{--claude:#338ced;--copilot:#e76624;--codex:#00a888;--c1:#338ced;--c2:#e76624;--c3:#00a888;--c4:#d28e05;--good:#3fbf77;--warn:#e0a52e;--bad:#f06a6a}
h1,h2,h3{margin:0} h1{font-size:22px} h2{font-size:22px;margin:6px 0 2px} h3{font-size:13px}
.muted{color:var(--vscode-descriptionForeground,#666);font-size:12px}
.head{display:flex;justify-content:space-between;align-items:center;gap:12px}
header{margin-bottom:18px}
.button{text-decoration:none;font-size:12px;padding:6px 14px;border-radius:6px;background:var(--vscode-button-background,#257de0);color:var(--vscode-button-foreground,#fff)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px;min-width:0}
.ok{--tone:var(--claude)} .near{--tone:var(--warn)} .full{--tone:var(--bad)} .off{--tone:var(--line)}
.hero{display:flex;align-items:center;gap:24px;flex-wrap:wrap}
.hero.ok{--tone:var(--good)}
.rail,.arc{fill:none;stroke-width:11} .rail{stroke:var(--line)} .arc{stroke:var(--tone);stroke-linecap:round}
svg text{fill:currentColor;text-anchor:middle} svg .num{font-size:32px;font-weight:700} svg .of{font-size:12px;opacity:.7}
.badge{display:inline-block;white-space:nowrap;font-size:11px;font-weight:600;padding:1px 9px;border-radius:10px;border:1px solid var(--tone)}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
.chips span{font-size:12px;padding:2px 10px;border-radius:10px;border:1px solid var(--line)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:12px 0}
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
section.list{margin-top:12px}
.scroll{overflow-x:auto} table{border-collapse:collapse;width:100%;margin-top:6px}
th,td{text-align:left;padding:8px;border-bottom:1px solid var(--line);white-space:nowrap}
tr:last-child td{border-bottom:0}
th{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.04em;color:var(--vscode-descriptionForeground,#666)}
.num{text-align:right;font-variant-numeric:tabular-nums}
.turns span{display:inline-block;width:28px;font-variant-numeric:tabular-nums} .turns .track{display:inline-block;width:80px;vertical-align:middle}
.tip{padding:10px 0;border-bottom:1px solid var(--line)} .tip:last-of-type{margin-bottom:8px}
.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
.heatmap{display:grid;grid-template-rows:repeat(7,16px);grid-auto-flow:column;grid-auto-columns:16px;gap:3px;margin:10px 0;overflow-x:auto}
.heatmap i,.legend i[class^=heat]{border-radius:2px;background:var(--c1)}
.legend i[class^=heat]{margin-right:3px}
.heatmap i.heat0,.legend i.heat0{background:var(--line)} i.heat1{opacity:.3} i.heat2{opacity:.5} i.heat3{opacity:.75}
.columns{display:flex;gap:2px;height:100px;margin:6px 0;border-bottom:1px solid var(--line)}
.columns div{flex:1;display:flex;align-items:flex-end;min-width:0}
.columns i{width:100%;background:var(--c1);border-radius:3px 3px 0 0}
.columns div:hover,.heatmap i:hover{outline:1px solid var(--vscode-focusBorder,#888)}
summary{cursor:pointer}
.calls{max-height:280px;overflow:auto} td.target{max-width:320px;overflow:hidden;text-overflow:ellipsis;font-family:var(--vscode-editor-font-family,monospace)}
.donut{display:flex;align-items:center;gap:18px;margin-top:10px} .donut>div{flex:1;min-width:0;font-size:12px}
.slice{fill:none;stroke-width:14}
.key{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px}
.trend{width:100%;height:130px;margin-top:8px;display:block}
.trend polyline{fill:none;stroke:var(--c1);stroke-width:2;vector-effect:non-scaling-stroke}
.trend line{stroke:var(--line);stroke-width:1;vector-effect:non-scaling-stroke}
.trend .warnline{stroke:var(--warn);stroke-dasharray:4 4}
.rules{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:14px 24px;margin-top:12px}
</style>
</head>
<body>
<header class="head"><div><h1>TurnKeeper</h1><div class="muted">Your usage on this computer</div></div>
<a class="button" href="command:turnkeeper.openSettings">Change limits</a></header>
${hero(chats[0], limits.limit, now)}
<div class="stats">
${stat('Turns today', today, limits.dailyWarn > 0 ? `Warning at ${limits.dailyWarn}` : 'No daily warning',
    limits.dailyWarn > 0 ? bar(today, limits.dailyWarn, todayState) : '')}
${stat('Last 7 days', week, trend)}
${stat('Tokens', short(sum(chats, 'tokens')), 'Chats on record')}
${stat('Estimated cost', money(sum(chats, 'cost')), 'Chats on record, not your bill')}
${stat('This month', money(spent), budget > 0 ? `Budget $${budget}` : 'No monthly budget',
    budget > 0 ? bar(spent, budget, level(spent, budget)[0]) : '')}
</div>
${toolCalls(calls, now)}
<div class="split">
${activity(days, now)}
${projects(chats)}
</div>
${planLimits(plan, now)}
${planLimits(codexPlan, now, 'Codex')}
${contextParts(chats)}
${coaching(chats)}
${charts({ days }, chats, limits, now)}
<section class="card list"><div class="head"><h3>Recent chats</h3>
<span class="muted">${plural(chats.length, 'chat')} recorded · ${blocked} blocked · ${plural(allTurns, 'turn')} in total</span></div>
<div class="scroll"><table>
<tr><th>Project</th><th>Tool</th><th>Turns</th><th class="num">Tokens</th><th class="num">Cost</th><th>Status</th></tr>
${table}
</table></div></section>
<section class="card list"><h3>Limits and warnings</h3><div class="rules">
${rule('Turns per chat', limits.limit, limits.limit, 'Blocks further prompts in that chat.')}
${rule('Warn at turn', limits.warnAt, limits.warnAt, 'Warns and asks for a handoff summary.')}
${rule('Context warning', limits.contextWarn, `${short(limits.contextWarn)} tokens`, 'Warns once. Claude Code and Codex.')}
${rule('Cold cache check', limits.cacheWarn ? 1 : 0, 'On', 'Stops one prompt after the cache expires. Claude Code only.')}
${rule('Tokens per chat', limits.tokenLimit, short(limits.tokenLimit), 'Optional budget, off unless you set it. Claude Code and Codex.')}
${rule('Cost per chat', limits.costLimit, `$${limits.costLimit}`, 'Optional budget, off unless you set it. Claude Code only.')}
${rule('Monthly budget', limits.monthlyBudget, `$${limits.monthlyBudget}`, 'Warns at 80% and 100%.')}
${rule('Trim long output', limits.trimOutput, `${short(limits.trimOutput)} characters`, 'Shortens Bash output. Claude Code only.')}
${rule('Load last handoff', limits.autoHandoff ? 1 : 0, 'On', 'A new chat starts with the last summary. Claude Code and Codex.')}
${rule('Guide compaction', limits.compactGuide ? 1 : 0, 'On', 'Asks /compact to keep goals and decisions. Claude Code only.')}
${rule('Daily warning', limits.dailyWarn, `${limits.dailyWarn} turns`, 'Warns only.')}
${rule('Total warning', limits.totalWarn, `${limits.totalWarn} turns`, 'Warns only.')}
</div></section>
</body>
</html>`;
}

module.exports = { render };
