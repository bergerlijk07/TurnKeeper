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
- [x] Do not create `.handoffs/` in a project until a handoff is needed.
- [x] Setting to turn off saving prompt text.
- [x] Clear message when `python3` is missing.
- [x] Remove hooks automatically on extension uninstall.
- [ ] Run the tests on macOS and Linux in GitHub Actions.
- [ ] Declare supported platforms. Windows stays out of 1.0.
Exit: tests pass on both systems.

## Phase 3: Listing (You decide, Claude writes)
- [ ] Decide publisher ID, extension name and license.
- [ ] Public GitHub repository; `repository` field in the manifest.
- [x] LICENSE and screenshots (CHANGELOG and 128x128 icon are done).
- [x] Package with `vsce` (`python3 build.py`).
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

## Feature roadmap (after PR #4)
Claude Code only unless said otherwise. A new setting goes in `build.py` (`groups`) and in
`KEYS` in `extension.js`. Each step is one pull request with tests and a README update.

### Step 1: Context and cold cache warnings
- [x] `transcript_usage()`: also return the last main-chat request's context size, its time, and
      whether it used the 5-minute or 1-hour cache.
- [x] Setting `contextWarn` (default 150000, `0` is off). Past it, suggest `/compact` or a new chat.
      Warn again only after `/compact` has brought the context back under it.
- [x] Setting `cacheWarn` (default on). If the cache has expired and the context is large, stop the
      prompt once, show the estimated cost to rebuild, and let the same prompt through when resent.
- [x] Tests: under and over the threshold, both cache lifetimes, resend, setting off.
Done when: both warnings show in a real VS Code chat, not only in tests.

### Step 2: 5-hour and weekly limit percentages
- [x] Checked 2026-12-28: public issue reports say the panel does not display a status line.
- [ ] First check that the VS Code chat panel runs a status line. If it does not, decide between
      terminal-only support and dropping this step.
- [ ] If it does: record `rate_limits`, keeping any status line the user already has. Remove Hooks
      restores it.
- [ ] Show both percentages in the status bar and dashboard. Warn and write a handoff at a setting.
- [ ] Missing fields show nothing. Check what Team and Enterprise plans send.
Done when: the numbers match `/usage`.

### Step 3: Windows and release basics
- [x] Hook command that works without `$HOME` or `python3` on Windows.
- [x] File locking on Windows (today it is skipped). Check paths and handoff files.
- [x] Tests on macOS, Linux and Windows in GitHub Actions.
- [x] CHANGELOG.
- [ ] LICENSE, icon and Marketplace listing (Phases 3 to 5 above).
Done when: a clean install works on all three systems.

### Step 4: Personal extras
- [x] Coaching trends: this week against last week.
- [ ] Copilot credits: first find out whether hooks or local files expose token counts.

Dashboard graphs were added alongside these steps.

### Step 5: Enterprise (start when a company is interested)
- [ ] Admin policy file, deployed by device management, that overrides and locks user settings.
- [ ] Opt-in OpenTelemetry export of coaching numbers, tagged by team, with no prompt text.
- [ ] Project budgets.
- [ ] Mode that saves no prompts, replies or handoffs, plus broader secret patterns.
- [ ] Check how managed Copilot settings affect Claude hooks in VS Code.

### Open questions
- Does the VS Code chat panel display hook messages (`systemMessage`)? Step 1 depends on it.
- Should the cold cache warning stop the prompt, or only tell you after it is sent?
