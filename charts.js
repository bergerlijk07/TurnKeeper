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

// `say` is the one-line takeaway: what the chart means, before the chart itself.
const card = (title, note, body, say = '') => `<section class="card list"><div class="head"><h3>${title}</h3>`
  + `<span class="muted">${note}</span></div>${say ? `<p class="say">${say}</p>` : ''}${body}</section>`;
const percent = (part, whole) => (whole > 0 ? Math.round((100 * part) / whole) : 0);
// "↑ 40%" reads well; "↑ 1572%" does not, so big jumps are given as times.
const change = (recent, before) => {
  if (!before) return '';
  if (recent === before) return 'same';
  if (recent >= before * 3) return `↑ ${(recent / before).toFixed(recent >= before * 10 ? 0 : 1)}×`;
  return `${recent > before ? '↑' : '↓'} ${Math.abs(Math.round((100 * (recent - before)) / before))}%`;
};
const empty = '<div class="muted">Appears after your next reply.</div>';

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
  const values = keys.map((key) => add(Object.values(turnDays[key] || {})));
  const max = Math.max(1, ...values);
  const cells = keys.map((key, i) => {
    const step = values[i] ? Math.ceil((4 * values[i]) / max) : 0;
    return `<i class="heat${step}" title="${dayName(key)}: ${values[i]} turn${values[i] === 1 ? '' : 's'}"></i>`;
  }).join('');
  // A month name above the first week that starts in it.
  const months = Array.from({ length: 13 }, (_, week) => {
    const month = keys[week * 7].slice(5, 7);
    const first = week === 0 || keys[(week - 1) * 7].slice(5, 7) !== month;
    return `<span>${first ? MONTHS[Number(month) - 1] : ''}</span>`;
  }).join('');
  const active = values.filter(Boolean).length;
  const best = values.indexOf(Math.max(...values));
  const say = active ? `You worked on <b>${active}</b> of the last ${span} days. Busiest: <b>${dayName(keys[best])}</b>, ${values[best]} turns.` : '';
  return card('Activity, last 13 weeks', `${dayName(keys[0])} to today`,
    '<div class="calendar"><div class="weekdays muted"><span></span><span>Mon</span><span></span><span>Wed</span><span></span><span>Fri</span><span></span></div>'
    + `<div><div class="months muted">${months}</div><div class="heatmap">${cells}</div></div></div>`
    + '<div class="legend muted">Fewer <span><i class="heat0"></i><i class="heat1"></i><i class="heat2"></i>'
    + '<i class="heat3"></i><i class="heat4"></i></span> More turns</div>', say);
}

// One measure per chart: 30 daily columns.
function columns(title, days, index, format, now) {
  const keys = Array.from({ length: 30 }, (_, i) => daysAgo(now, 29 - i));
  const values = keys.map((key) => (days[key] ? days[key][index] : 0));
  const max = Math.max(...values);
  if (!max) return card(title, 'last 30 days', empty);
  const bars = values.map((value, i) => `<div title="${dayName(keys[i])}: ${format(value)}">`
    + `<i class="${value === max ? 'peak' : ''}" style="height:${(100 * value) / max}%"></i></div>`).join('');
  const rows = keys.map((key, i) => (values[i]
    ? `<tr><td>${dayName(key)}</td><td class="num">${format(values[i])}</td></tr>` : '')).join('');
  const say = `<b>${dayName(keys[values.indexOf(max)])}</b> alone was ${percent(max, add(values))}% of these 30 days.`;
  return card(title, `${format(add(values))} in 30 days`, `<div class="scale muted">${format(max)}</div>`
    + `<div class="columns">${bars}</div><div class="head muted"><span>${dayName(keys[0])}</span><span>Today</span></div>`
    + `<details><summary class="muted">Table</summary><table>${rows}</table></details>`, say);
}

// One bar split into shares, with each part explained. Slices keep the order given, and so their colors.
function split(title, slices, say) {
  const total = add(slices.map((s) => s[1]));
  if (!total) return card(title, 'estimated', empty);
  const segments = slices.map(([name, value], i) => (value > 0 ? `<i style="flex:${value} 1 0;background:var(--c${i + 1})" `
    + `title="${escape(name)}: ${dollars(value)}"></i>` : '')).join('');
  const keys = slices.map(([name, value, meaning], i) => `<div class="part"><div class="head"><span><i class="key" style="background:var(--c${i + 1})"></i>`
    + `${escape(name)}</span><span><b>${percent(value, total)}%</b> <span class="muted">${dollars(value)}</span></span></div>`
    + `${meaning ? `<div class="muted">${meaning}</div>` : ''}</div>`).join('');
  const top = slices.reduce((a, b) => (b[1] > a[1] ? b : a));
  return card(title, 'estimated', `<div class="stack">${segments}</div>${keys}`, say(escape(top[0]), percent(top[1], total)));
}

function byKind(chats) {
  const part = (key) => add(chats.map((chat) => chat.detail && chat.detail[key]));
  return split('Cost by token type', [
    ['Cache reads', part('read'), 'Reading the chat so far again'],
    ['Cache writes', part('write'), 'Saving context so it can be read again'],
    ['Output', part('output'), 'What the model wrote'],
    ['New input', part('input'), 'Text sent for the first time']],
  (name, share) => `Biggest share: <b>${name}</b>, ${share}%.`);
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
  return split('Cost by model', slices, (name, share) => `<b>${name}</b> accounts for ${share}% of cost.`);
}

function topTools(chats) {
  const all = ranked(chats, 'tools');
  const rows = all.slice(0, 8);
  const max = rows.length ? rows[0][1] : 1;
  const name = (full) => escape(full.replace(/^mcp__.*__/, ''));
  return card('Most used tools', 'calls', rows.length ? rows.map(([full, value]) => `<div class="project">`
    + `<div class="head"><span title="${escape(full)}">${name(full)}</span><b>${value}</b></div>`
    + `<div class="track ok"><div class="fill" style="width:${(100 * value) / max}%"></div></div></div>`).join('') : empty,
  rows.length ? `<b>${name(rows[0][0])}</b> is ${percent(rows[0][1], add(all.map((r) => r[1])))}% of all tool calls.` : '');
}

// Context sent with each reply of the latest chat that has more than one.
function contextGrowth(chats, warnAt) {
  const chat = chats.find((x) => x.detail && x.detail.timeline && x.detail.timeline.length > 1);
  if (!chat) return card('Context per reply', 'latest chat', empty);
  const points = chat.detail.timeline.map(Number);
  const latest = points[points.length - 1];
  const top = Math.max(...points, warnAt > 0 ? warnAt : 0) * 1.08;
  const step = 600 / (points.length - 1);
  const y = (value) => (118 - (110 * value) / top).toFixed(1);
  const line = points.map((value, i) => `${(step * i).toFixed(1)},${y(value)}`).join(' ');
  const mark = warnAt > 0 ? `<line class="warnline" x1="0" x2="600" y1="${y(warnAt)}" y2="${y(warnAt)}"/>` : '';
  const hits = points.map((value, i) => `<rect x="${(step * (i - 0.5)).toFixed(1)}" y="0" width="${step.toFixed(1)}" `
    + `height="120" fill="transparent"><title>Reply ${i + 1} of ${points.length}: ${short(value)} tokens</title></rect>`).join('');
  let say = `The latest reply carried <b>${short(latest)}</b> tokens of history.`;
  if (warnAt > 0) {
    say += latest >= warnAt ? ' That is past the warning line: compact or start a new chat.'
      : ` ${short(warnAt - latest)} left before the warning.`;
  }
  return card('Context per reply', `latest chat, now ${short(latest)}`,
    '<svg class="trend" viewBox="0 0 600 120" preserveAspectRatio="none" role="img" aria-label="Context size per reply">'
    + `<polygon points="0,118 ${line} 600,118"/><line x1="0" x2="600" y1="118" y2="118"/>${mark}<polyline points="${line}"/>${hits}</svg>`
    + `<div class="head muted"><span>First reply: ${short(points[0])}</span>`
    + `${warnAt > 0 ? `<span>Dashed line: warning at ${short(warnAt)}</span>` : ''}<span>Now: ${short(latest)}</span></div>`, say);
}

// This week against the week before. Lower is better for all of them.
function weekly(days, now) {
  const week = (from, index) => add(Array.from({ length: 7 }, (_, i) => (days[daysAgo(now, from + i)] || [])[index]));
  const rows = [['Estimated cost', 1, dollars], ['Tokens', 0, short], ['Cache rebuilds', 2, short],
    ['Very large tool results', 3, short]].map(([name, index, format]) => {
    const recent = week(0, index);
    const before = week(7, index);
    const moved = change(recent, before) || '—';
    const tone = !before || recent === before ? '' : recent > before ? 'worse' : 'better';
    return `<tr><td>${name}</td><td class="num">${format(recent)}</td><td class="num">${format(before)}</td>`
      + `<td class="num ${tone}">${moved}</td></tr>`;
  }).join('');
  return card('Habits, week on week', 'lower is better', '<div class="scroll"><table><tr><th></th>'
    + '<th class="num">Last 7 days</th><th class="num">7 days before</th><th class="num">Change</th></tr>'
    + `${rows}</table></div>`);
}

function charts(usage, chats, limits, now) {
  const days = dailyTotals(chats);
  return {
    calendar: heatmap(usage.days || {}, now),
    daily: `<div class="pair">${columns('Cost per day', days, 1, dollars, now)}${columns('Tokens per day', days, 0, short, now)}</div>`,
    spend: `<div class="pair">${byKind(chats)}${byModel(chats)}</div>`,
    context: contextGrowth(chats, limits.contextWarn),
    tools: topTools(chats),
    habits: weekly(days, now),
  };
}

module.exports = { charts, escape, change };
