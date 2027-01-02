// Run by VS Code, under plain Node, after the extension is uninstalled and VS Code restarts.
// Removes the hooks so they do not keep running without the extension. Usage data is kept.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const python = require('./python');

const script = path.join(os.homedir(), '.turnkeeper', 'turn_limit.py');
if (fs.existsSync(script)) execFileSync(python, ['-X', 'utf8', script, '--uninstall'], { stdio: 'inherit' });
