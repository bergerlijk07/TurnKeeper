// The dashboard's charts, as script-free HTML and SVG. Hover text comes from `title`.
// Colors are the --c1 to --c4 variables the page defines, always used in that order.

// Titles, names and numbers can come from transcripts, so escape them all.
const escape = (value) => String(value).replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const short = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${Math.round(n)}`);
const dollars = (n) => `$${(Number(n) || 0).toFixed(2)}`;
const two = (n) => String(n).padStart(2, '0');
const dayKey = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
const daysAgo = (now, n) => dayKey(new Date(now.getFullYear(), now.getMonth(), now.getDate() - n));
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const dayName = (key) => `${MONTHS[Number(key.slice(5, 7)) - 1]} ${Number(key.slice(8, 10))}`;
const add = (values) => values.reduce((a, b) => a + (Number(b) || 0), 0);

const card = (title, note, body) => `<section class="card list"><div class="head"><h3>${title}</h3>`
  + `<span class="muted">${note}</span></div>${body}</section>`;
const empty = '<div class="muted">Appears after your next reply in a Claude Code chat.</div>';

// Per-day [tokens, dollars, cache rebuilds, large tool results], added up over every chat.
function dailyTotals(chats) {
  const days = {};
  for (const chat of chats) {
    for (const [key, values] of Object.entries((chat.detail && chat.detail.days) || {})) {
      const day = days[key] || (days[key] = [0, 0, 0, 0]);
      values.forEach((value, i) => { day[i] += Number(value) || 0; });
    }
  }
  return days;
}

// A square per day for the last 13 weeks, darker for more turns.
function heatmap(turnDays, now) {
  const span = 12 * 7 + now.getDay() + 1; // ends today, starts on a Sunday
  const keys = Array.from({ length: span }, (_, i) => daysAgo(now, span - 1 - i));
  const count = (key) => add(Object.values(turnDays[key] || {}));
  const max = Math.max(1, ...keys.map(count));
  const cells = keys.map((key) => {
    const value = count(key);
    const step = value ? Math.ceil((4 * value) / max) : 0;
    return `<i class="heat${step}" title="${dayName(key)}: ${value} turn${value === 1 ? '' : 's'}"></i>`;
  }).join('');
  return card('Activity, last 13 weeks', `${dayName(keys[0])} to today`, `<div class="heatmap">${cells}</div>`
    + '<div class="legend muted">Fewer <span><i class="heat0"></i><i class="heat1"></i><i class="heat2"></i>'
    + '<i class="heat3"></i><i class="heat4"></i></span> More turns</div>');
}

// One measure per chart: 30 daily columns.
function columns(title, days, index, format, now) {
  const keys = Array.from({ length: 30 }, (_, i) => daysAgo(now, 29 - i));
  const values = keys.map((key) => (days[key] ? days[key][index] : 0));
  const max = Math.max(...values);
  if (!max) return card(title, 'last 30 days', empty);
  const bars = values.map((value, i) => `<div title="${dayName(keys[i])}: ${format(value)}">`
    + `<i style="height:${(100 * value) / max}%"></i></div>`).join('');
  const rows = keys.map((key, i) => (values[i]
    ? `<tr><td>${dayName(key)}</td><td class="num">${format(values[i])}</td></tr>` : '')).join('');
  return card(title, `${format(add(values))} in 30 days`, `<div class="muted">Highest day ${format(max)}</div>`
    + `<div class="columns">${bars}</div><div class="head muted"><span>${dayName(keys[0])}</span><span>Today</span></div>`
    + `<details><summary class="muted">Table</summary><table>${rows}</table></details>`);
}

// Slices keep the order given, and so their colors.
function donut(title, note, slices) {
  const total = add(slices.map((s) => s[1]));
  if (!total) return card(title, note, empty);
  const round = 2 * Math.PI * 40;
  let offset = 0;
  const arcs = slices.map(([name, value], i) => {
    const length = (round * value) / total;
    const arc = `<circle class="slice" cx="50" cy="50" r="40" stroke="var(--c${i + 1})" `
      + `stroke-dasharray="${Math.max(0, length - 1.2).toFixed(1)} ${round.toFixed(1)}" `
      + `stroke-dashoffset="${(-offset).toFixed(1)}" transform="rotate(-90 50 50)">`
      + `<title>${escape(name)}: ${dollars(value)}</title></circle>`;
    offset += length;
    return value > 0 ? arc : '';
  }).join('');
  const keys = slices.map(([name, value], i) => `<div class="head"><span><i class="key" style="background:var(--c${i + 1})"></i>`
    + `${escape(name)}</span><span>${dollars(value)} · ${Math.round((100 * value) / total)}%</span></div>`).join('');
  return card(title, note, `<div class="donut"><svg viewBox="0 0 100 100" width="112" height="112" role="img" `
    + `aria-label="${escape(title)}">${arcs}</svg><div>${keys}</div></div>`);
}

function byKind(chats) {
  const part = (key) => add(chats.map((chat) => chat.detail && chat.detail[key]));
  return donut('Cost by token type', 'estimated', [['Cache reads', part('read')], ['Cache writes', part('write')],
    ['Output', part('output')], ['New input', part('input')]]);
}

// Add up a {name: number} field across chats, largest first.
function ranked(chats, key) {
  const totals = new Map();
  for (const chat of chats) {
    for (const [name, value] of Object.entries((chat.detail && chat.detail[key]) || {})) {
      totals.set(name, (totals.get(name) || 0) + (Number(value) || 0));
    }
  }
  return [...totals].sort((a, b) => b[1] - a[1]);
}

function byModel(chats) {
  const sorted = ranked(chats, 'models').map(([name, value]) => [name.replace(/^claude-/, ''), value]);
  const slices = sorted.length > 4
    ? [...sorted.slice(0, 3), ['Other', add(sorted.slice(3).map((s) => s[1]))]] : sorted;
  return donut('Cost by model', 'estimated', slices);
}

function topTools(chats) {
  const rows = ranked(chats, 'tools').slice(0, 8);
  const max = rows.length ? rows[0][1] : 1;
  return card('Most used tools', 'calls', rows.length ? rows.map(([name, value]) => `<div class="project">`
    + `<div class="head"><span title="${escape(name)}">${escape(name.replace(/^mcp__.*__/, ''))}</span><b>${value}</b></div>`
    + `<div class="track ok"><div class="fill" style="width:${(100 * value) / max}%"></div></div></div>`).join('') : empty);
}

// Context sent with each reply of the latest chat that has more than one.
function contextGrowth(chats, warnAt) {
  const chat = chats.find((c) => c.detail && c.detail.timeline && c.detail.timeline.length > 1);
  if (!chat) return card('Context per reply', 'latest chat', empty);
  const points = chat.detail.timeline.map(Number);
  const top = Math.max(...points, warnAt > 0 ? warnAt : 0);
  const step = 600 / (points.length - 1);
  const y = (value) => (118 - (110 * value) / top).toFixed(1);
  const line = points.map((value, i) => `${(step * i).toFixed(1)},${y(value)}`).join(' ');
  const mark = warnAt > 0 ? `<line class="warnline" x1="0" x2="600" y1="${y(warnAt)}" y2="${y(warnAt)}"/>` : '';
  const hits = points.map((value, i) => `<rect x="${(step * (i - 0.5)).toFixed(1)}" y="0" width="${step.toFixed(1)}" `
    + `height="120" fill="transparent"><title>Reply ${i + 1} of ${points.length}: ${short(value)} tokens</title></rect>`).join('');
  return card('Context per reply', `latest chat, now ${short(points[points.length - 1])}`,
    `<div class="muted">Highest ${short(Math.max(...points))} tokens`
    + `${warnAt > 0 ? ` · dashed line: warning at ${short(warnAt)}` : ''}</div>`
    + '<svg class="trend" viewBox="0 0 600 120" preserveAspectRatio="none" role="img" aria-label="Context size per reply">'
    + `<line x1="0" x2="600" y1="118" y2="118"/>${mark}<polyline points="${line}"/>${hits}</svg>`);
}

// This week against the week before. Lower is better for all of them.
function weekly(days, now) {
  const week = (from, index) => add(Array.from({ length: 7 }, (_, i) => (days[daysAgo(now, from + i)] || [])[index]));
  const rows = [['Estimated cost', 1, dollars], ['Tokens', 0, short], ['Cache rebuilds', 2, short],
    ['Very large tool results', 3, short]].map(([name, index, format]) => {
    const recent = week(0, index);
    const before = week(7, index);
    let change = '—';
    if (before) {
      change = recent === before ? 'same'
        : `${recent > before ? '↑' : '↓'} ${Math.abs(Math.round((100 * (recent - before)) / before))}%`;
    }
    return `<tr><td>${name}</td><td class="num">${format(recent)}</td><td class="num">${format(before)}</td>`
      + `<td class="num">${change}</td></tr>`;
  }).join('');
  return card('Habits, week on week', 'lower is better', '<div class="scroll"><table><tr><th></th>'
    + '<th class="num">Last 7 days</th><th class="num">7 days before</th><th class="num">Change</th></tr>'
    + `${rows}</table></div>`);
}

function charts(usage, chats, limits, now) {
  const days = dailyTotals(chats);
  return `${heatmap(usage.days || {}, now)}
<div class="pair">${columns('Cost per day', days, 1, dollars, now)}${columns('Tokens per day', days, 0, short, now)}</div>
<div class="pair">${byKind(chats)}${byModel(chats)}</div>
${contextGrowth(chats, limits.contextWarn)}
<div class="pair">${topTools(chats)}${weekly(days, now)}</div>`;
}

module.exports = { charts, escape };
