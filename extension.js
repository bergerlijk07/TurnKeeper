const vscode = require('vscode');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFile } = require('child_process');

const HOME_DIR = path.join(os.homedir(), '.turnkeeper');
const SCRIPT = path.join(HOME_DIR, 'turn_limit.py');
const CONFIG = path.join(HOME_DIR, 'config.json');
const USAGE = path.join(HOME_DIR, 'usage.json');
const COPILOT = path.join(os.homedir(), '.copilot', 'hooks', 'turnkeeper.json');
const KEYS = ['enabled', 'warnAt', 'limit', 'dailyWarn', 'totalWarn', 'notifications'];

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

function saveConfig() {
  const values = {};
  for (const key of KEYS) values[key] = settings().get(key);
  fs.mkdirSync(HOME_DIR, { recursive: true });
  fs.writeFileSync(CONFIG, JSON.stringify(values, null, 2));
}

function runScript(context, flag) {
  const script = path.join(context.extensionPath, 'turn_limit.py');
  return new Promise((resolve, reject) => {
    execFile('python3', [script, flag], (error, stdout, stderr) =>
      error ? reject(new Error(stderr || error.message)) : resolve(stdout.trim()));
  });
}

function activate(context) {
  const output = vscode.window.createOutputChannel('TurnKeeper');
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 50);
  status.command = 'turnkeeper.showUsage';

  const refresh = () => {
    const usage = readJson(USAGE, { total: 0, days: {} });
    const count = Object.values(usage.days[today()] || {}).reduce((a, b) => a + b, 0);
    const daily = settings().get('dailyWarn');
    const on = installed() && settings().get('enabled');
    status.text = on ? `$(comment-discussion) ${count} turns today` : '$(circle-slash) TurnKeeper off';
    status.tooltip = `${usage.total} turns in total. Click for details.`;
    status.backgroundColor = on && daily > 0 && count >= daily
      ? new vscode.ThemeColor('statusBarItem.warningBackground') : undefined;
    status.show();
  };

  const run = async (flag) => {
    try {
      const text = await runScript(context, flag);
      output.appendLine(text);
      return text;
    } catch (error) {
      vscode.window.showErrorMessage(`TurnKeeper: ${error.message}`);
      return undefined;
    } finally {
      refresh();
    }
  };

  const install = async () => {
    saveConfig();
    if (await run('--install') !== undefined) {
      vscode.window.showInformationMessage('TurnKeeper hooks installed. Start a new chat to use them.');
    }
  };

  const commands = {
    install,
    uninstall: async () => {
      if (await run('--uninstall') !== undefined) {
        vscode.window.showInformationMessage('TurnKeeper hooks removed.');
      }
    },
    showUsage: async () => { if (await run('--usage') !== undefined) output.show(); },
    openSettings: () => vscode.commands.executeCommand('workbench.action.openSettings', 'turnkeeper'),
    openHandoff: async () => {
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

  saveConfig();
  context.subscriptions.push(output, status, vscode.workspace.onDidChangeConfiguration((event) => {
    if (event.affectsConfiguration('turnkeeper')) { saveConfig(); refresh(); }
  }));
  fs.watchFile(USAGE, { interval: 3000 }, refresh);
  const timer = setInterval(refresh, 60000); // rolls the count over at midnight
  context.subscriptions.push({ dispose: () => { fs.unwatchFile(USAGE, refresh); clearInterval(timer); } });
  refresh();

  if (installed()) {
    // Keep the installed script in step with the extension version.
    const bundled = fs.readFileSync(path.join(context.extensionPath, 'turn_limit.py'), 'utf8');
    if (fs.readFileSync(SCRIPT, 'utf8') !== bundled) run('--install');
  } else {
    vscode.window.showInformationMessage(
      'TurnKeeper: install hooks for Claude Code and Copilot? This edits your user-level hook settings.',
      'Install').then((choice) => { if (choice === 'Install') install(); });
  }
}

module.exports = { activate, deactivate() {} };
