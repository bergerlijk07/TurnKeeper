# TurnKeeper: plan to a public Marketplace release

## Where we are
Built: extension with settings, commands, status bar, hook script, listing text, hand-built VSIX.
Checked: simulated hook input, a stand-in for the VS Code API, VSIX install in a throwaway profile.
Not checked: behavior inside real VS Code with real Claude Code and Copilot chats.

## Phase 1: Prove it works (You test, Claude fixes)
- [ ] Move the source to a permanent folder and put it under git.
- [ ] Install the VSIX. Run Install Hooks.
- [ ] Claude Code: warning, handoff summary, blocked prompt.
- [ ] Copilot: is the hook loaded, is each turn counted once, what happens past the limit.
- [ ] Settings changes apply; status bar updates; Remove Hooks leaves other hooks intact.
Exit: every item behaves as the README says, or the README is changed to match.

## Phase 2: Harden (Claude)
- [ ] Do not create `.handoffs/` in a project until a handoff is needed.
- [ ] Setting to turn off saving prompt text.
- [ ] Clear message when `python3` is missing.
- [ ] Remove hooks automatically on extension uninstall.
- [ ] Commit the tests and run them on macOS and Linux in GitHub Actions.
- [ ] Declare supported platforms. Windows stays out of 1.0.
Exit: tests pass on both systems.

## Phase 3: Listing (You decide, Claude writes)
- [ ] Decide publisher ID, extension name and license.
- [ ] Public GitHub repository; `repository` field in the manifest.
- [ ] LICENSE, CHANGELOG, 128x128 PNG icon, screenshots.
- [ ] Package with `npx @vscode/vsce package`.
Exit: package builds with no warnings.

## Phase 4: Beta (You)
- [ ] Give the VSIX to a few users, including one on a clean machine.
- [ ] Fix what they report.
Exit: a new user can install and use it from the README alone.

## Phase 5: Publish (You)
- [ ] Create the publisher at https://marketplace.visualstudio.com/manage
- [ ] Upload the VSIX (New extension > Visual Studio Code).
- [ ] Install from the Marketplace and repeat the Phase 1 checks.

## Phase 6: Maintain
- [ ] Publish updates through GitHub Actions trusted publishing.
- [ ] Recheck hook behavior when VS Code, Claude Code or Copilot change their hook formats.

## Main risks
| Risk | Effect | Response |
|---|---|---|
| Copilot cannot block a prompt | Limit is weaker there | Test in Phase 1; say so in the listing |
| Hook formats change | Checks silently stop | Tests, and retest after updates |
| Prompt text saved in projects | Privacy concern | Disclose; add the off setting |
| Name already taken | Upload rejected | Have a second name ready |
