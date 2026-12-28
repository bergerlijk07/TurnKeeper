// The dashboard page. Plain HTML and CSS with no scripts, built from the local files.
const path = require('path');

const escape = (value) => String(value).replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const short = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`);
const sum = (rows, key) => rows.reduce((total, row) => total + (Number(row[key]) || 0), 0);
// Chats started without a folder run in a throwaway one whose name means nothing.
const folder = (project) => {
  const name = path.basename(String(project || ''));
  return name.startsWith('scratch-') ? 'No folder' : name;
};

const card = (label, value) => `<div class="card">${escape(label)}<b>${escape(value)}</b></div>`;

function bars(rows) {
  const max = Math.max(1, ...rows.map(([, value]) => value));
  return rows.map(([label, value]) => `<div class="row"><span>${escape(label)}</span>`
    + `<div class="track"><div class="bar" style="width:${(100 * value) / max}%"></div></div>`
    + `<span class="num">${escape(short(value))}</span></div>`).join('');
}

function render(usage, sessions, limits) {
  const chats = Object.values(sessions)
    .sort((a, b) => String(b.updated).localeCompare(String(a.updated)));
  const days = Object.entries(usage.days || {}).sort().slice(-14)
    .map(([date, tools]) => [date, Object.values(tools).reduce((a, b) => a + b, 0)]);
  const set = (value, text = value) => (value > 0 ? text : 'Off');
  const blocked = chats.filter((chat) => chat.blocked).length;

  const table = chats.slice(0, 20).map((chat) => `<tr><td>${escape(folder(chat.project))}</td>`
    + `<td>${escape(String(chat.updated || '').slice(0, 16).replace('T', ' '))}</td>`
    + `<td>${escape(chat.tool || '')}</td><td>${escape(chat.turns || 0)}</td>`
    + `<td>${escape(chat.tokens ? short(chat.tokens) : '—')}</td>`
    + `<td>${chat.tokens ? `$${(Number(chat.cost) || 0).toFixed(2)}${chat.costPartial ? '+' : ''}` : '—'}</td>`
    + `<td>${chat.blocked ? 'Yes' : 'No'}</td></tr>`).join('');

  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TurnKeeper Dashboard</title>
<style>
body{font-family:var(--vscode-font-family,system-ui);color:var(--vscode-foreground,#222);padding:16px}
h1{font-size:20px;margin:0 0 4px} h2{font-size:14px;margin:24px 0 8px}
.muted{color:var(--vscode-descriptionForeground,#666)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.card{border:1px solid var(--vscode-widget-border,#8884);border-radius:6px;padding:12px}
.card b{display:block;font-size:22px;margin-top:4px}
.row{display:grid;grid-template-columns:140px 1fr 56px;gap:8px;align-items:center;margin-top:6px}
.row span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.track{background:var(--vscode-widget-border,#8883);border-radius:3px;height:12px}
.bar{background:var(--vscode-charts-blue,#3b82f6);border-radius:3px;height:12px}
.num{text-align:right}
.scroll{overflow-x:auto} table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:4px 8px;border-bottom:1px solid var(--vscode-widget-border,#8884);white-space:nowrap}
</style>
</head>
<body>
<h1>TurnKeeper Dashboard</h1>
<div class="muted">${chats.length ? `${blocked} of ${chats.length} recorded chats were blocked at a limit.`
    : 'No chats recorded yet. Send a prompt in a Claude Code or Copilot chat.'}</div>

<h2>Limits set</h2>
<div class="grid">
${card('Turns per chat', set(limits.limit))}
${card('Warn at turn', set(limits.warnAt))}
${card('Tokens per chat', set(limits.tokenLimit, short(limits.tokenLimit)))}
${card('Cost per chat', set(limits.costLimit, `$${limits.costLimit}`))}
${card('Daily warning (turns)', set(limits.dailyWarn))}
${card('Total warning (turns)', set(limits.totalWarn))}
</div>

<h2>Totals</h2>
<div class="grid">
${card('Turns counted', usage.total || 0)}
${card('Recorded chats', chats.length)}
${card('Tokens in recorded chats', short(sum(chats, 'tokens')))}
${card('Estimated cost of them', `$${sum(chats, 'cost').toFixed(2)}`)}
</div>

<h2>Turns per day (last 14 days with use)</h2>
${days.length ? bars(days) : '<div class="muted">Nothing yet.</div>'}

<h2>Recent chats</h2>
<div class="scroll"><table>
<tr><th>Project</th><th>Last used</th><th>Tool</th><th>Turns</th><th>Tokens</th><th>Cost</th><th>Blocked</th></tr>
${table}
</table></div>
</body>
</html>`;
}

module.exports = { render };
