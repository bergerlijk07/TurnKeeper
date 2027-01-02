# Try TurnKeeper (beta)

TurnKeeper limits the turns in a Claude Code, Codex or GitHub Copilot chat, warns about heavy use,
and writes a handoff summary so you can continue in a fresh chat.

## You need
- macOS or Linux (Windows is new and not yet tried on a real machine)
- VS Code with Claude Code, Codex and/or GitHub Copilot
- `python3` (check with `python3 --version`; on Windows, `python`)

## Before you install
- TurnKeeper asks to add hooks to your Claude Code, Codex and Copilot user settings. Choose **Install Hooks**.
  They also apply outside VS Code. In Codex, run `/hooks` once to trust them.
- It saves the start of each prompt on your computer, and writes handoff files to a `.handoffs/`
  folder inside your project when a chat needs one.

## Install
1. Download the `.vsix` file from the [newest release](https://github.com/bergerlijk07/TurnKeeper/releases) (under **Assets**).
2. In VS Code open **Extensions**, click **...**, choose **Install from VSIX...** and pick the file.
3. Run **Developer: Reload Window** from the Command Palette (Cmd+Shift+P or Ctrl+Shift+P).
4. Choose **Install Hooks** in the pop-up, then start a new chat.
5. Send one prompt, then run **TurnKeeper: Check Setup** to see that the hook ran.

## Try it (5 minutes)
1. In Settings, search "TurnKeeper". Set **Warn At** to 3 and **Limit** to 5.
2. Send six short prompts in a new chat.
3. Expect a handoff summary after the 3rd reply, and the 6th prompt to be blocked (Copilot may only block tools).
4. Click **Continue in New Chat** in the pop-up. A new chat should open with the prompt filled in.
5. Check the status bar shows your turn count, then run **TurnKeeper: Weekly Report**.
6. Set the values back to 15 and 25.

## Remove
Uninstall the extension and restart VS Code. That removes the hooks.

## Upgrading from 1.4.0 or earlier
Uninstall the old TurnKeeper first, or both copies will run.

## Send feedback
[Open an issue](https://github.com/bergerlijk07/TurnKeeper/issues/new?template=feedback.md) (needs a GitHub account).
Issues are public: do not paste prompts, handoff files, code or keys that are private.
