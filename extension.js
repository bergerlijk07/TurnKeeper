const vscode = require('vscode');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFile } = require('child_process');
const { render, limitsFor } = require('./dashboard');
const { fetchOrg, checkKey, csv } = require('./org');
const python = require('./python');

const HOME_DIR = path.join(os.homedir(), '.turnkeeper');
const SCRIPT = path.join(HOME_DIR, 'turn_limit.py');
const CONFIG = path.join(HOME_DIR, 'config.json');
const USAGE = path.join(HOME_DIR, 'usage.json');
const SESSIONS = path.join(HOME_DIR, 'sessions.json');
const LIMITS = path.join(HOME_DIR, 'limits.json');
const CALLS = path.join(HOME_DIR, 'calls.jsonl');
const CODEX_LIMITS = path.join(HOME_DIR, 'limits-codex.json');
const DECLINED = 'turnkeeper.hooksDeclined'; // remembers "Don't Ask Again" and Remove Hooks
const ORG_KEY = 'turnkeeper.analyticsKey'; // its name in VS Code's secret storage
const STALE = 15 * 60 * 1000;
const COPILOT = path.join(os.homedir(), '.copilot', 'hooks', 'turnkeeper.json');
const KEYS = ['enabled', 'warnAt', 'limit', 'dailyWarn', 'totalWarn', 'notifications',
  'tokenLimit', 'costLimit', 'savePrompts', 'topicNudge', 'promptCoach', 'contextWarn', 'autoCompact', 'cacheWarn',
  'autoHandoff', 'compactGuide', 'trimOutput', 'monthlyBudget', 'toolLog',
  'handoffDays', 'compactReset', 'projectLimits'];

const settings = () => vscode.workspace.getConfiguration('turnkeeper');
const installed = () => fs.existsSync(COPILOT) && fs.existsSync(SCRIPT);
const readJson = (file, fallback) => {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch { return fallback; }
};
const today = () => {
  const d = new Date();
  const two = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
};

const readCalls = () => {
  let text = '';
  try { text = fs.readFileSync(CALLS, 'utf8'); } catch { return []; }
  return text.split('\n').flatMap((line) => {
    try { return [JSON.parse(line)]; } catch { return []; }
  });
};

// The page is redrawn as tool calls arrive, so put the reader back where they were.
const keepScroll = (html) => {
  const nonce = require('crypto').randomBytes(16).toString('base64');
  return html.replace("default-src 'none';", `default-src 'none'; script-src 'nonce-${nonce}';`)
    .replace('</body>', `<script nonce="${nonce}">const api = acquireVsCodeApi();
const list = document.querySelector('.calls');
const was = api.getState() || {};
scrollTo(0, was.page || 0);
if (list) list.scrollTop = was.list || 0;
addEventListener('scroll', () => api.setState({ page: scrollY, list: list ? list.scrollTop : 0 }), true);
</script></body>`);
};

const real = (file) => {
  try { return fs.realpathSync(file); } catch { return file; }
};
const inside = (child, parent) => child === parent || child.startsWith(parent + path.sep);

// The most recently active chat in the folders open in this window.
function latestChat() {
  const folders = (vscode.workspace.workspaceFolders || []).map((f) => real(f.uri.fsPath));
  return Object.entries(readJson(SESSIONS, {}))
    .map(([id, chat]) => ({ id, ...chat }))
    .filter((chat) => folders.some((f) => inside(real(chat.project), f) || inside(f, real(chat.project))))
    .sort((a, b) => b.updated.localeCompare(a.updated))[0];
}

const short = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`);

// Open a new chat with the handoff filled in, ready for the user to send.
async function openChat(tool, prompt) {
  try {
    if (tool === 'copilot') {
      await vscode.commands.executeCommand('workbench.action.chat.newChat');
      if (prompt) {
        await vscode.commands.executeCommand('workbench.action.chat.open', { query: prompt, isPartialQuery: true });
      }
    } else if (tool === 'codex') {
      await vscode.commands.executeCommand('chatgpt.newCodexPanel');
      // Codex has no way to fill in the prompt from here.
      if (prompt) {
        await vscode.env.clipboard.writeText(prompt);
        vscode.window.showInformationMessage('The handoff prompt is on your clipboard: paste it into the new Codex chat.');
      }
    } else {
      await vscode.commands.executeCommand('claude-vscode.editor.open', undefined, prompt || undefined);
    }
  } catch {
    if (prompt) await vscode.env.clipboard.writeText(prompt);
    vscode.window.showWarningMessage(prompt
      ? 'TurnKeeper could not open a new chat. The prompt is on your clipboard: paste it into a new chat.'
      : 'TurnKeeper could not open a new chat. Start one yourself.');
  }
}

function saveConfig(extensionId) {
  const values = {};
  for (const key of KEYS) values[key] = settings().get(key);
  // The scheme differs between VS Code, Insiders and forks, so the hook cannot guess it.
  values.continueLink = `${vscode.env.uriScheme}://${extensionId}/continue`;
  fs.mkdirSync(HOME_DIR, { recursive: true });
  fs.writeFileSync(CONFIG, JSON.stringify(values, null, 2));
}

// Folders are compared by their real paths, as the hook does.
const projectLimits = () => Object.fromEntries(Object.entries(settings().get('projectLimits') || {})
  .map(([folder, values]) => [real(folder.replace(/^~(?=$|[\\/])/, os.homedir())), values]));

function runScript(context, ...args) {
  const script = path.join(context.extensionPath, 'turn_limit.py');
  return new Promise((resolve, reject) => {
    execFile(python, ['-X', 'utf8', script, ...args], (error, stdout, stderr) => {
      if (!error) return resolve(stdout.trim());
      return reject(new Error(error.code === 'ENOENT'
        ? `${python} was not found. Install Python 3, then restart VS Code.`
        : stderr || error.message));
    });
  });
}

function activate(context) {
  const output = vscode.window.createOutputChannel('TurnKeeper');
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 50);
  status.command = 'turnkeeper.dashboard';
  // A labelled button, since the meter does not look clickable. Lower priority puts it just after.
  const button = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 49);
  button.command = 'turnkeeper.dashboard';
  button.text = '$(graph) Dashboard';
  button.tooltip = 'Open the TurnKeeper dashboard';
  button.show();

  let panel;
  let drawn; // the page without the script, whose nonce changes every time
  let tab = 'mine';
  // Held in memory only: other people's usage is never written to disk unless you export it.
  const org = { connected: false, loading: false, error: '', data: null };
  let generation = 0; // drops an answer that arrives after disconnecting or reconnecting
  const drawDashboard = () => {
    if (!panel) return;
    const limits = Object.fromEntries(KEYS.map((key) => [key, settings().get(key)]));
    limits.projectLimits = projectLimits();
    const sessions = readJson(SESSIONS, {});
    for (const chat of Object.values(sessions)) chat.gone = !chat.handoff || !fs.existsSync(chat.project);
    const html = render(readJson(USAGE, { total: 0, days: {} }), sessions, limits,
      new Date(), readJson(LIMITS, {}), readCalls(), readJson(CODEX_LIMITS, {}), { tab, org });
    if (html === drawn) return;
    drawn = html;
    panel.webview.html = keepScroll(html);
  };

  const loadOrg = async (force) => {
    const key = await context.secrets.get(ORG_KEY);
    org.connected = Boolean(key);
    const fresh = org.data && Date.now() - new Date(org.data.fetched) < STALE;
    if (!key || org.loading || (fresh && !force)) return drawDashboard();
    const mine = ++generation;
    org.loading = true;
    org.error = '';
    drawDashboard();
    try {
      const data = await fetchOrg(key);
      if (mine === generation) org.data = data;
    } catch (error) {
      if (mine === generation) {
        org.error = error.status === 401 || error.status === 403
          ? `The key was not accepted: ${error.message}. Disconnect and connect with an Analytics API key.` : error.message;
      }
    }
    if (mine === generation) org.loading = false;
    return drawDashboard();
  };

  const forgetOrg = () => {
    generation += 1;
    Object.assign(org, { connected: false, loading: false, error: '', data: null });
  };

  const connectOrg = async () => {
    const key = ((await vscode.window.showInputBox({
      title: 'Connect organization',
      prompt: 'Paste a Claude Enterprise Analytics API key (read:analytics). It is kept in VS Code\'s secret storage.',
      password: true,
      ignoreFocusOut: true,
    })) || '').trim();
    if (!key) return undefined;
    try {
      await checkKey(key);
    } catch (error) {
      return vscode.window.showErrorMessage(`TurnKeeper: the key was not saved. ${error.message}`);
    }
    await context.secrets.store(ORG_KEY, key);
    forgetOrg();
    await showTab('org');
    return undefined;
  };

  const disconnectOrg = async () => {
    await context.secrets.delete(ORG_KEY);
    forgetOrg();
    drawDashboard();
    return vscode.window.showInformationMessage('TurnKeeper removed the key from this computer. To revoke it, delete it in claude.ai.');
  };

  const exportOrg = async () => {
    if (!org.data) return vscode.window.showInformationMessage('Nothing to export yet. Open the Organization tab first.');
    const file = await vscode.window.showSaveDialog({
      defaultUri: vscode.Uri.file(path.join(os.homedir(), `claude-usage-${org.data.from}-to-${org.data.to}.csv`)),
      filters: { CSV: ['csv'] },
    });
    if (!file) return undefined;
    fs.writeFileSync(file.fsPath, csv(org.data), { mode: 0o600 });
    return vscode.window.showInformationMessage(`TurnKeeper: saved ${file.fsPath}. It holds personal data, so share it with care.`);
  };

  const openDashboard = () => {
    if (panel) return panel.reveal();
    panel = vscode.window.createWebviewPanel('turnkeeper.dashboard', 'TurnKeeper Dashboard',
      vscode.ViewColumn.Active, { enableScripts: true, enableCommandUris: ['openSettings', 'continueFrom', 'showTab',
        'connectOrg', 'refreshOrg', 'exportOrg', 'disconnectOrg'].map((name) => `turnkeeper.${name}`) });
    panel.onDidDispose(() => { panel = undefined; drawn = undefined; });
    sync();
    return drawDashboard();
  };

  const showTab = async (name) => {
    tab = name === 'org' ? 'org' : 'mine';
    openDashboard();
    if (tab === 'org') return loadOrg();
    return drawDashboard();
  };

  const refresh = () => {
    const usage = readJson(USAGE, { total: 0, days: {} });
    const count = Object.values(usage.days[today()] || {}).reduce((a, b) => a + b, 0);
    const daily = settings().get('dailyWarn');
    const on = installed() && settings().get('enabled');
    let chat = latestChat();
    if (chat && Date.now() - new Date(chat.updated) > 12 * 3600 * 1000) chat = undefined;
    const own = limitsFor(chat, {
      limit: settings().get('limit'), warnAt: settings().get('warnAt'), tokenLimit: settings().get('tokenLimit'),
      costLimit: settings().get('costLimit'), projectLimits: projectLimits(),
    });
    const { limit } = own;
    const meter = chat
      ? `Turn ${chat.turns}${limit > 0 ? ` of ${limit}` : ''} · `
      : `Limit: ${limit > 0 ? limit : 'off'} · `;
    status.text = on ? `$(comment-discussion) ${meter}${count} today` : '$(circle-slash) TurnKeeper off';
    const spent = chat && chat.tokens
      ? `This chat: ${short(chat.tokens)} tokens${chat.cost || !chat.costPartial ? `, about $${chat.cost.toFixed(2)}${chat.costPartial ? ' or more' : ''}` : ''}. ` : '';
    const at = (value, text = value) => (value > 0 ? text : 'off');
    const { warnAt, tokenLimit: tokens, costLimit: cost } = own;
    status.tooltip = [
      `${spent}${count} turns today, ${usage.total} in total.`,
      `Turn limit: ${at(limit)} (warn at ${at(warnAt)})`,
      `Chat token limit: ${at(tokens, short(tokens))}`,
      `Chat cost limit: ${at(cost, `$${cost}`)}`,
      `Daily warning: ${at(daily)}`,
      'Click to open the dashboard.',
    ].join('\n');
    const last = chat && ((limit > 0 && chat.turns >= limit) || chat.blocked);
    status.backgroundColor = on && (last || (daily > 0 && count >= daily))
      ? new vscode.ThemeColor('statusBarItem.warningBackground') : undefined;
    status.show();
    drawDashboard();
  };

  const run = async (...args) => {
    try {
      const text = await runScript(context, ...args);
      output.appendLine(text);
      return text;
    } catch (error) {
      vscode.window.showErrorMessage(`TurnKeeper: ${error.message}`);
      return undefined;
    } finally {
      refresh();
    }
  };

  // Copilot writes tokens and credits to its chat files after the hooks have run.
  let syncing = false;
  const sync = async () => {
    if (syncing || !installed() || !settings().get('enabled')) return;
    syncing = true;
    try { await runScript(context, '--sync'); } catch (error) { output.appendLine(error.message); }
    syncing = false;
  };

  const setAuto = (on) => settings().update('autoInstallHooks', on, vscode.ConfigurationTarget.Global);

  const install = async () => {
    await setAuto(true);
    await context.globalState.update(DECLINED, false);
    saveConfig(context.extension.id);
    if (await run('--install') === undefined) return false;
    vscode.window.showInformationMessage('TurnKeeper hooks installed. Start a new chat to use them. In Codex, run /hooks once to trust them.');
    return true;
  };

  // Writes the chat's handoff file, which short chats do not have yet.
  const writeHandoff = async (id) => {
    try {
      return JSON.parse(await runScript(context, '--handoff', id));
    } catch (error) {
      output.appendLine(error.message);
      return undefined;
    }
  };

  const continueChat = async (chat = latestChat()) => {
    if (chat && chat.id && !fs.existsSync(chat.handoff)) await writeHandoff(chat.id);
    if (!chat || !fs.existsSync(chat.handoff)) {
      return vscode.window.showInformationMessage('No handoff for this chat. TurnKeeper keeps none for imported or removed chats.');
    }
    return openChat(chat.tool, `Read the handoff file at "${chat.handoff}" and continue from where it left off.`);
  };

  const chatById = (id) => {
    const chats = readJson(SESSIONS, {});
    return Object.prototype.hasOwnProperty.call(chats, id) ? { id, ...chats[id] } : undefined;
  };

  // A hook cannot send a message, so the request goes on the clipboard for you to paste.
  let waiting; // stops the last watch for a summary
  const handoffNow = async () => {
    const chat = latestChat();
    const files = chat && await writeHandoff(chat.id);
    if (!files) return vscode.window.showInformationMessage('No chat to hand off yet. Send a prompt first.');
    // The mark keeps it from counting as a turn or being blocked.
    await vscode.env.clipboard.writeText(`[turn-limit] Write a handoff summary to ${files.summary} with these headings: `
      + 'Goal, Done, Decisions and why, Open problems, Next steps, Key files. Do not include passwords, keys or tokens.');
    if (waiting) waiting();
    const watch = async (now) => {
      if (!now.mtimeMs || now.mtimeMs < started) return;
      waiting();
      const choice = await vscode.window.showInformationMessage('TurnKeeper: the handoff summary is written.', 'Continue in New Chat');
      if (choice) await continueChat(chat);
    };
    const started = Date.now() - 1000;
    fs.watchFile(files.summary, { interval: 2000 }, watch);
    waiting = () => { fs.unwatchFile(files.summary, watch); waiting = undefined; };
    return vscode.window.showInformationMessage('TurnKeeper: paste into your current chat and send, to get a handoff summary.');
  };
  context.subscriptions.push({ dispose: () => { if (waiting) waiting(); } });

  const continueFrom = async (id) => {
    if (typeof id === 'string') {
      const chat = chatById(id);
      return chat ? continueChat(chat) : vscode.window.showInformationMessage('That chat is no longer on record.');
    }
    const items = Object.entries(readJson(SESSIONS, {}))
      .filter(([, chat]) => chat.handoff && !chat.imported)
      .sort((a, b) => b[1].updated.localeCompare(a[1].updated))
      .map(([key, chat]) => ({ id: key, label: path.basename(chat.project),
        description: `${chat.updated.slice(0, 16).replace('T', ' ')} · ${chat.turns} turns`, detail: key }));
    const pick = await vscode.window.showQuickPick(items, { placeHolder: 'Continue from which chat?' });
    return pick ? continueChat(chatById(pick.id)) : undefined;
  };

  const setProjectLimits = async () => {
    const folder = (vscode.workspace.workspaceFolders || [])[0];
    if (!folder) return vscode.window.showInformationMessage('Open a folder first.');
    const key = real(folder.uri.fsPath);
    const all = { ...projectLimits() };
    const values = {};
    for (const [name, label] of [['warnAt', 'Warn at turn'], ['limit', 'Turn limit']]) {
      const given = await vscode.window.showInputBox({
        prompt: `${label} for ${path.basename(key)}. 0 is off, empty uses your usual setting.`,
        value: String((all[key] || {})[name] ?? ''),
        validateInput: (text) => (/^\d*$/.test(text) ? undefined : 'Enter a whole number.'),
      });
      if (given === undefined) return undefined; // cancelled
      if (given) values[name] = Number(given);
    }
    const kept = { ...all[key], warnAt: undefined, limit: undefined, ...values };
    for (const name of Object.keys(kept)) if (kept[name] === undefined) delete kept[name];
    if (Object.keys(kept).length) all[key] = kept; else delete all[key];
    return settings().update('projectLimits', all, vscode.ConfigurationTarget.Global);
  };

  // The link in a blocked message. Any web page can open it, so it only takes a
  // chat ID that is already on record, and the prompt is filled in but not sent.
  context.subscriptions.push(vscode.window.registerUriHandler({
    handleUri(uri) {
      if (uri.path !== '/continue') return undefined;
      const id = new URLSearchParams(uri.query).get('session');
      const chats = readJson(SESSIONS, {});
      return continueChat(Object.prototype.hasOwnProperty.call(chats, id) ? chats[id] : undefined);
    },
  }));

  // Offer a new chat when the hook has just blocked a prompt or spotted a new topic.
  const seen = new Set();
  const offer = async (quiet) => {
    const chat = latestChat();
    if (!chat) return;
    for (const kind of ['blocked', 'nudge', 'heavy']) {
      const key = `${chat.id} ${kind} ${chat[kind]}`;
      if (!chat[kind] || seen.has(key)) continue;
      seen.add(key);
      if (quiet) continue;
      if (kind === 'blocked') {
        const why = chat.blockReason === 'budget' ? 'Chat budget reached.' : 'Turn limit reached.';
        const choice = await vscode.window.showWarningMessage(`TurnKeeper: ${why}`, 'Continue in New Chat');
        if (choice) await continueChat(chat);
      } else if (kind === 'heavy') {
        const choice = await vscode.window.showInformationMessage(
          'TurnKeeper: this chat is getting large. Hand it off and start fresh?', 'Hand Off Now');
        if (choice) await handoffNow();
      } else {
        const choice = await vscode.window.showInformationMessage(
          'TurnKeeper: this looks like a new topic. A fresh chat would cost less.', 'Open New Chat');
        if (choice) await openChat(chat.tool, '');
      }
    }
  };

  const commands = {
    install,
    continueChat: () => continueChat(),
    continueFrom,
    handoffNow,
    projectLimits: setProjectLimits,
    checkSetup: async () => {
      const text = await run('--doctor');
      if (text === undefined) return;
      const doc = await vscode.workspace.openTextDocument({ content: text, language: 'markdown' });
      await vscode.window.showTextDocument(doc);
    },
    dashboard: () => {
      openDashboard();
      if (tab === 'org') loadOrg();
    },
    showTab,
    connectOrg,
    disconnectOrg,
    exportOrg,
    refreshOrg: () => loadOrg(true),
    organization: () => showTab('org'),
    weeklyReport: async () => {
      const text = await run('--report');
      if (text === undefined) return;
      const doc = await vscode.workspace.openTextDocument({ content: text, language: 'markdown' });
      await vscode.window.showTextDocument(doc);
    },
    recommendLimit: async () => {
      const text = await run('--recommend');
      if (text === undefined) return;
      const { limit, reason } = JSON.parse(text);
      if (!limit || limit === settings().get('limit')) {
        const keep = limit ? ` Your limit of ${limit} fits.` : '';
        return vscode.window.showInformationMessage(`TurnKeeper: ${reason}${keep}`);
      }
      const apply = `Set Limit to ${limit}`;
      if (await vscode.window.showInformationMessage(`TurnKeeper: ${reason}`, apply) === apply) {
        await settings().update('limit', limit, vscode.ConfigurationTarget.Global);
      }
    },
    uninstall: async () => {
      await setAuto(false); // otherwise the next start would put them back
      await context.globalState.update(DECLINED, true);
      if (await run('--uninstall') !== undefined) {
        vscode.window.showInformationMessage('TurnKeeper hooks removed.');
      }
    },
    showUsage: async () => { if (await run('--usage') !== undefined) output.show(); },
    openSettings: () => vscode.commands.executeCommand('workbench.action.openSettings', `@ext:${context.extension.id}`),
    openHandoff: async () => {
      const latest = latestChat();
      if (latest && !fs.existsSync(latest.handoff)) await writeHandoff(latest.id); // short chats have none yet
      const files = [];
      for (const folder of vscode.workspace.workspaceFolders || []) {
        const dir = path.join(folder.uri.fsPath, '.handoffs');
        if (!fs.existsSync(dir)) continue;
        for (const name of fs.readdirSync(dir)) {
          if (name.startsWith('handoff-') && name.endsWith('.md')) files.push(path.join(dir, name));
        }
      }
      if (!files.length) return vscode.window.showInformationMessage('No handoff file in this project yet.');
      files.sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs);
      return vscode.window.showTextDocument(vscode.Uri.file(files[0]));
    },
  };
  for (const [name, handler] of Object.entries(commands)) {
    context.subscriptions.push(vscode.commands.registerCommand(`turnkeeper.${name}`, handler));
  }

  // Anything that stops auto-compaction from working as set must not stay hidden in the log.
  const showCompactNotes = (text) => {
    const notes = (text || '').split('\n').filter((line) => line.startsWith('Auto-compact:'));
    if (notes.length) vscode.window.showWarningMessage(`TurnKeeper: ${notes.join(' ')}`);
  };

  saveConfig(context.extension.id);
  context.subscriptions.push(output, status, button,vscode.workspace.onDidChangeConfiguration((event) => {
    if (!event.affectsConfiguration('turnkeeper')) return;
    saveConfig(context.extension.id);
    // Auto-compact lives in the agents' own settings, so it has to be written there.
    const applies = ['autoCompact', 'enabled'].some((key) => event.affectsConfiguration(`turnkeeper.${key}`));
    if (applies && installed()) run('--install').then(showCompactNotes);
    refresh();
  }));
  fs.watchFile(USAGE, { interval: 3000 }, refresh);
  fs.watchFile(CALLS, { interval: 1000 }, drawDashboard);
  offer(true); // do not repeat old notices after a restart
  const changed = () => { refresh(); offer(false); };
  fs.watchFile(SESSIONS, { interval: 1000 }, changed);
  const timer = setInterval(() => { refresh(); sync(); }, 60000); // rolls the count over at midnight
  context.subscriptions.push({ dispose: () => { fs.unwatchFile(USAGE, refresh); fs.unwatchFile(SESSIONS, changed); fs.unwatchFile(CALLS, drawDashboard); clearInterval(timer); } });
  refresh();

  // Show chats from before TurnKeeper too. Chats already measured are skipped.
  const importHistory = () => run('--import');

  if (installed()) {
    // Keep the installed script in step with the extension version.
    const bundled = fs.readFileSync(path.join(context.extensionPath, 'turn_limit.py'), 'utf8');
    // Also reapply auto-compact, in case the setting changed while VS Code was closed.
    if (fs.readFileSync(SCRIPT, 'utf8') !== bundled || settings().get('autoCompact') > 0) {
      run('--install').then(importHistory);
    }
    else importHistory();
  } else if (settings().get('autoInstallHooks')) {
    run('--install').then((result) => (result === undefined ? undefined : importHistory()));
  } else if (settings().inspect('autoInstallHooks').globalValue === undefined && !context.globalState.get(DECLINED)) {
    offerHooks();
  }

  // Nothing outside TurnKeeper's own folder is edited until you agree.
  async function offerHooks() {
    // The hooks are Python, so do not offer what cannot run.
    const found = await new Promise((resolve) => execFile(python, ['--version'], (error) => resolve(!error)));
    if (!found) {
      return vscode.window.showWarningMessage(`TurnKeeper needs Python 3, and ${python} did not run. Install it, then restart VS Code.`);
    }
    const choice = await vscode.window.showInformationMessage(
      'TurnKeeper works through hooks in your Claude Code, Codex and Copilot user settings. They also run outside VS Code. Add them now?',
      'Install Hooks', "Don't Ask Again");
    if (choice === "Don't Ask Again") return context.globalState.update(DECLINED, true);
    if (choice === 'Install Hooks' && await install()) await importHistory();
    return undefined;
  }
}

module.exports = { activate, deactivate() {} };
