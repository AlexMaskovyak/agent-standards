# Agent standards

[Read the engineering standards](AGENTS.md) for writing code, designing tests and reviewing changes across projects and coding assistants.

[Try promotion safely](#try-promotion-safely) in a disposable installation before changing your active instructions.

## Command guide

Run these commands from the checkout root. Preview local edits before installing updates.

| Command | Effect |
| --- | --- |
| `python3 install.py --check` | Verify local rules, managed skills and detected assistant connections without fetching or writing. |
| `python3 install.py --promote --dry-run` | Preview public and private edits without writing. |
| `python3 install.py --promote` | Apply approved edits to their sources or record a completed public commit. |
| `python3 install.py` | Install committed rules, private preferences and managed skill links locally. |
| `python3 install.py --recover --dry-run` | Preview recovery without writing, fetching or prompting. |
| `python3 install.py --recover` | Back up and rebuild a damaged or untracked installation after explicit approval. |
| `python3 install.py --update` | Fetch and install upstream rules and skills. Read [One-time upgrade](#one-time-upgrade) first. |

## Install on macOS or Linux

Edit private preferences in `~/.agents/personal.md`. The installer combines them with committed public standards in `~/.agents/AGENTS.md`. Without private preferences it installs only public rules. Direct edits to the generated file block subsequent installs until you [promote edits](#promote-edits-from-installed-rules) or [recover your changes](#recover-your-changes).

With Git, Python 3.9 or later and [Skillshare](https://skillshare.runkids.cc/), run these commands once. Install Skillshare first (on macOS, `brew install skillshare`; on Linux follow its official installation guide and install Bubblewrap with your package manager). If you already have a checkout, skip the clone and replace `$HOME/.agents/agent-standards` with its actual path in every command, including updates. For an older checkout, follow the [one-time upgrade](#one-time-upgrade) first.

```sh
git clone https://github.com/AlexMaskovyak/agent-standards.git "$HOME/.agents/agent-standards"
python3 "$HOME/.agents/agent-standards/install.py"
```

Keep optional private rules in `~/.agents/personal.md`, outside the checkout. Run the installer again after editing them. It appends them to the installed copy. Keep that copy private. Hosted reviewers need the applicable project rules in their own checkout.

## Connect assistants once

Point each assistant at `~/.agents/AGENTS.md` once. The installer preserves existing instruction files. Scheduled updates can register the Claude runtime audit hook described below. For example, if Codex has no existing instructions, run these commands to create a link. If the link command fails, inspect the existing file and preserve any rules you need.

```sh
mkdir -p "$HOME/.codex"
ln -s "$HOME/.agents/AGENTS.md" "$HOME/.codex/AGENTS.md"
```

For Claude Code, add this line to `~/.claude/CLAUDE.md` once, keeping your other instructions. Run `/context` in a new session and look for `.agents/AGENTS.md` under memory files.

```text
@../.agents/AGENTS.md
```

For T3, check the provider settings for the home each assistant uses. Claude Code using the same home reads the existing import. For a shared Codex home such as `~/.t3/codex-shared`, use that path in the Codex link commands above.

If you use these T3 profiles, the following commands read the configured links. Expect each to point to `~/.agents/AGENTS.md`. If the paths differ, check the provider's home and preserve existing instructions before changing any link.

```sh
ls -l "$HOME/.t3/codex-shared/AGENTS.md"
ls -l "$HOME"/.t3/userdata/providers/antigravity/*/config/GEMINI.md
```

## Managed skills

The canonical, provider-independent skills live in [skills/](skills/) in this
repository. Each skill has a directory with a `SKILL.md` and may contain
tracked scripts or references. The frontend regression testing skill is
available without a ChatGPT account, plugin or model call.

Normal installation, recovery and `--update` connect committed skills to the
following documented global skill discovery directories:

| Assistant | Location |
| --- | --- |
| Codex (CLI and local desktop), T3 Codex | `~/.agents/skills/` (shared) |
| Claude Code, T3 Claude using the same home | `~/.claude/skills/` |
| Antigravity, if native Gemini or T3 Antigravity is detected | `~/.gemini/config/skills/` |
| Each detected T3 Antigravity profile | `~/.t3/userdata/providers/antigravity/<profile>/config/skills/` |

[Skillshare](https://github.com/runkids/skillshare) owns skill distribution,
conflict handling and synchronization diagnostics. The installer uses the
normal global Skillshare configuration (`~/.config/skillshare/config.yaml`,
or the configured XDG directory). `SKILLSHARE_CONFIG` in the installer's
environment overrides that path; relative paths are interpreted from the
checkout. A shell-only environment override does not reach the scheduled
launchd job. It initializes an absent configuration
with the canonical checkout's `skills/` directory as source, without
importing local skills, installing bundled skills or initializing another
Git repository. It registers missing detected targets in merge mode
(per-skill directory links), including T3 profiles. Existing safe merge or
copy targets are preserved; an unrelated source, unsafe target, whole-folder
symlink mode, or filters on required targets are reported rather than
silently changing the configuration. Global Skillshare sync also writes to
registered projects, so the installer refuses a configuration with registered
projects rather than modifying project files from a global scheduled job.

Unrelated local skills are preserved and same-name conflicts are reported
by Skillshare. Use the installer's `--check` for read-only verification.
For more detail, `skillshare diff -g` is a native troubleshooting command;
it can migrate old configuration, registry files and operation logs outside
the installer's protections. Review legacy metadata before running it, and
choose how to reconcile conflicts before retrying. The installer never runs
`sync --force`.
Skillshare normally retires managed skills removed from a nonempty source;
if the last skill is removed it deliberately preserves the old targets to
protect against an unavailable source. The check reports this condition
rather than forcing deletion. Inspect and explicitly reconcile it with
Skillshare before continuing. Symlinked discovery roots resolving inside
home and outside the checkout are supported, including T3 profiles sharing
the native Gemini root. Deleted provider directories with an exact
installer-registered target are removed through Skillshare after complete
discovery. Missing, undiscovered targets with user-assigned names and
existing installer-named directories without a detected provider require
review; the installer will not remove them or recreate a deleted directory.
Relative source and target paths in Skillshare's configuration are interpreted
from the checkout, just as they are by the CLI during installation.

### One-time upgrade and automatic updates

On macOS install the external CLI once (tested with Skillshare v0.38.10):

```sh
brew install skillshare
python3 "$HOME/.agents/agent-standards/install.py" --update
python3 "$HOME/.agents/agent-standards/install.py" --update
python3 "$HOME/.agents/agent-standards/install.py" --check
```

The second update ensures a newly fetched installer runs the new integration,
even when the first invocation began with old code. If Skillshare already
has a different source configured, stop and review its source and targets;
do not reset or overwrite an existing configuration. The installer reports
this conflict. See [Skillshare source configuration](https://skillshare.runkids.cc/docs/understand/source-and-targets/).

The existing 15-minute macOS updater now calls Skillshare through the same
installer; the existing launchd PATH includes the Homebrew binary directory.
There is no separate updater or unattended CLI installation. Keep the CLI
available to launchd (default Homebrew installation and default XDG config
location). The updater fetches and fast-forwards canonical Git, then calls
Skillshare sync and diff, even if the rules have not changed. It does not
call Skillshare pull, push, collect, upgrade or sync --all: those operations
have broader scope. The existing private-rule composition and assistant
instruction/runtime connection checks are unchanged.

```sh
python3 "$HOME/.agents/agent-standards/install.py" --check
python3 "$HOME/.agents/agent-standards/auto_update.py" --status
```

The installer inspects Skillshare with filesystem writes blocked by macOS's built-in
`sandbox-exec`, or Linux's Bubblewrap (`bwrap`). On Linux, install Bubblewrap
using your distribution's package manager before installing, updating or checking skills. If write
protection is unavailable or cannot start, verification fails rather than
running a potentially writing command. This prevents even Skillshare's
automatic configuration migrations and operation logs during checks and
before accepting an existing configuration for an update. Authorized native
initialization, target configuration and synchronization permit writes outside
the canonical checkout only. For example, legacy Skillshare registry metadata
may be migrated to a local configuration file, but not into the Git repository.

The check fails on missing targets, canonical source drift,
unresolved Skillshare differences, or a canonical skill excluded by per-skill
routing from a required global target. The installer checks the committed
source inventory and exact bytes, rejects a dirty checkout, feature branch
or detached HEAD, and refuses to overwrite ignored local files during Git
fast-forward. Existing symlinked skills immediately expose checkout changes,
even local edits, before verification detects them; develop skills in a
separate checkout/worktree and merge the reviewed changes to main. The
AGENTS.md-only promotion workflow may temporarily use a branch in the
installation checkout; return to main before install or check.

### Contribute skills

Use Skillshare's native collection preview to identify locally authored
skills rather than building a second collection tool. Direct Skillshare
commands, even previews, can perform legacy migrations; run them as part of
an intentional review workflow, not as the read-only installation check:

```sh
skillshare collect --all --dry-run -g
```

Review the selected files and classify private or project-only material
before collecting. Collection writes the configured source; subsequent sync connects the
collected resources to targets. Do not automatically collect from all targets or
force conflicts. Work on an intentional review branch, preserve local
content, and commit only approved shared resources in a normal PR; do not
use Skillshare push to bypass review. Merge to main, return the installation
checkout to clean main, and allow the existing updater to distribute it.
The scheduler refuses dirty or non-main checkouts rather than publishing
them. Do not put personal instructions or credentials in the shared skills
source.

These checks verify local configuration and Skillshare-reported discovery
paths, not that a running model activated a skill. Restart or open a new
agent session if its skill inventory is cached. Additional provider homes
can be registered with `skillshare target add`; custom project skill
precedence and hosted ChatGPT skill copies are outside the local installer's
authority. See [Skillshare sync](https://skillshare.runkids.cc/docs/reference/commands/sync/)
and [Skillshare sync modes](https://skillshare.runkids.cc/docs/understand/sync-modes/).

## Verify assistant connections

Every `--check` and `--update` now inspects the documented provider homes above,
including every detected T3 Antigravity profile. A symbolic link must resolve to
the live shared AGENTS.md, not a separate copy. A nonempty Codex
`AGENTS.override.md` takes precedence and must itself link to the shared rules.
Claude Code must have a standalone
import pointing to the shared rules (or a direct symbolic link). Invalid or missing
entry points in detected homes are reported and cause a nonzero exit; the installer
never replaces instruction entry points. Missing provider homes are reported as
not detected, not as verified. Custom provider homes outside the documented paths
are not discovered by this check.

```sh
python3 "$HOME/.agents/agent-standards/install.py" --check
```

Read the per-assistant result and detected/verified count. The scheduled updater
runs the same check even if no rules changed. Its log records any broken connection.
### Runtime evidence without model calls

The same checks report runtime evidence independently of the file links.

- Codex and T3 Codex: inspect the newest modified local session rollout in
  each documented home. Codex 0.180.0 persists model-visible instruction
  state in `world_state` records. Compare the entire global instructions after
  Codex trims surrounding whitespace, allowing its explicit project-doc separator.
  Unlabeled extra instructions are not treated as an exact match. Old or
  incomplete rules are reported separately. Sessions over 32 MiB or without
  the supported state format are not attested. No transcript contents are
  printed or saved by this check.
- Claude Code: updates register an `InstructionsLoaded` command hook in
  regular `~/.claude/settings.json`, preserving unrelated settings and hooks.
  The original settings file is retained in a private `agent-standards-*`
  directory beside it. A busy installer lock leaves settings unchanged and runtime evidence unavailable
  until the next update. The hook writes only a SHA-256 hash and time to
  `~/.agents/claude-instruction-load.json` when Claude reports loading the
  shared file. This proves a load event and the file bytes at callback time,
  not the exact model input. Symlinked settings, disabled hooks, or malformed
  settings are not changed. Start a fresh Claude session to produce evidence.
  To disable the hook, remove the installer command entry from
  `hooks.InstructionsLoaded` and disable automatic updates first.
- T3 Antigravity: no documented machine-readable instruction-load evidence
  was found. Configuration is checked, but runtime is reported unsupported.

The checks do not launch agents, make model calls, or prove obedience. Runtime
pending, stale, unavailable or unsupported results are diagnostic: a running
session can legitimately retain older instructions after an update. Start a
fresh session and check again. Missing or incorrect instruction connections
still cause a nonzero exit. Only the newest Codex recording and the last
Claude callback are inspected, not every active session or custom provider home.

Implementation references: [Codex 0.180.0 world state](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/core/src/context/world_state/agents_md.rs)
and [Claude Code InstructionsLoaded](https://code.claude.com/docs/en/hooks#instructionsloaded).

## Check installed rules

For example, after changing `personal.md`, run this read-only check. It compares your installed file with the last successful installation and checks whether local sources have changed. It never fetches updates.

```sh
python3 "$HOME/.agents/agent-standards/install.py" --check
```

`Current` and exit code zero mean the installation matches local sources. A nonzero exit explains what needs attention. For changed sources or a matching installation without a checkpoint, run the install command below. It writes the rules and a private `~/.agents/install-state.json` containing the Git revision, UTC time and SHA-256 hashes of the public, private and generated files. Absent preferences use the hash of empty input.

```sh
python3 "$HOME/.agents/agent-standards/install.py"
```

An older installation without a checkpoint must match the local sources exactly before the installer can adopt it. The checkpoint detects accidental edits. Anyone able to rewrite both files can also change the recorded hashes.

## Promote edits from installed rules

For example, if you edited a shared test rule and a private tool preference in `~/.agents/AGENTS.md`, preview both changes before reinstalling. The installer reads the previous public rules from the recorded Git commit. New checkpoints also contain a recoverable, **unencrypted** copy of the private preferences. Keep the checkpoint, backups and terminal output private. Preview requires printable UTF-8 with LF line endings and allows tabs. Review other content manually.

1. Start in the clean checkout used for installation. You need the previous commit, a checkpoint and the edited active file. Close editors before applying. Run this read-only preview locally. It shows separate diffs and does not fetch, write or prompt.

   ```sh
   python3 install.py --promote --dry-run
   ```

2. Check every public addition for private information. The first line of the previously installed private file marks the start of private rules. Keep that line unique and leave the blank separator intact. Without an installed private file, **all edits are proposed as public**. Cancel if the split is wrong. Move private edits into the private section or use [manual recovery](#recover-your-changes). The installer cannot identify secrets by meaning.

3. For public changes, switch to a new branch first. This example creates a local branch. Choose a different name if it already exists.

   ```sh
   git switch -c promote-agent-rules
   ```

4. Run the following command. It repeats the preview and writes only after you type `promote`. Any other answer cancels. The installer preserves the active file and verifies that the resulting sources reproduce its exact bytes. Private-only changes update the checkpoint immediately.

   ```sh
   python3 install.py --promote
   ```

5. If public rules changed, review the unstaged diff. Once satisfied, commit only the shared file and run promotion again to record the committed revision. Confirm the preview again. Nothing is pushed automatically. Use your normal PR workflow for publication.

   ```sh
   git diff -- AGENTS.md
   git commit -m "Promote shared agent instructions" -- AGENTS.md
   python3 install.py --promote
   ```

6. For private-only edits on main, run `python3 install.py --check`.
   For a public change, publish and merge the promotion through your normal PR
   workflow, switch the installation checkout back to main, then run
   `python3 install.py --update` and `python3 install.py --check`. Expect
   `Current`. Verification intentionally rejects feature branches and detached
   HEAD even when they contain the same commit as main.

If a source changed independently, the private boundary is ambiguous, or the previous commit is unavailable, stop and reconcile manually. Older checkpoints without private snapshots require the original preferences to match their recorded hash. For missing checkpoints, follow [recovery](#recover-your-changes) before installing.

Promotion requires regular source files and atomic exchange on the same filesystem as `~/.agents`. Each changed file is saved separately. If interrupted, keep the printed private recovery directory, inspect both sources and compare them with the unchanged active file. Recover wanted edits before retrying. As with [open editor saves](#recover-saves-from-an-open-editor), remove backups manually only after closing writers and verifying the result.

## One-time upgrade

If your installer lacks `--check`, **do not run its `--update` command**. The old process can overwrite edits even after fetching the new code. From a clean local `main` branch, update the checkout through Git first. These commands change the checkout and then check the installed rules without replacing them.

```sh
git -C "$HOME/.agents/agent-standards" pull --ff-only origin main &&
  python3 "$HOME/.agents/agent-standards/install.py" --check
```

If Git fails, preserve local changes and resolve the checkout issue first. If the check reports no checkpoint, run the [local install](#check-installed-rules). If the public rules changed since your last install, even an untouched older file can differ. [Review the differences](#recover-your-changes) before replacing it.

## Apply updates

After the [one-time upgrade](#one-time-upgrade), use the checkpoint-aware installer for future updates. GitHub merges do not update your machine automatically. Run this command from any directory to fetch and install the latest `origin/main` from a clean local `main` branch.

```sh
python3 "$HOME/.agents/agent-standards/install.py" --update
```

A successful install prints the commit and destination. Start a fresh session and allow the next scheduled check to report runtime evidence.

For checkout errors, inspect `git -C "$HOME/.agents/agent-standards" status -sb` and preserve local work before retrying. The installer checks for direct edits before fetching. A successful update can advance the checkout even if a later file write fails.

## Automatic updates on macOS

After completing installation and resolving any reported local edits, register the
background updater once from your logged-in Mac. This first checks and updates the
existing installation, validates the LaunchAgent with macOS, registers it and waits
up to 60 seconds for a successful first scheduled run. It preserves private preferences and registers the Claude audit hook when supported. If the first run is unsuccessful or still running,
inspect its status and log; the registered job remains available.

```sh
python3 "$HOME/.agents/agent-standards/auto_update.py" --enable
```

At login and every 15 minutes while the Mac is awake, launchd runs the existing
checkpoint-aware installer with `--update`. Linked assistants reference the updated file. Runtime evidence is checked when available. If the upstream and local
sources are unchanged, the updater does not replace the instructions or create
recovery backups. No model inference is involved.

The job stops safely on local edits, a dirty checkout, or a Git failure and tries
again on its next scheduled run. Check the log and launchd status locally:

```sh
python3 "$HOME/.agents/agent-standards/auto_update.py" --status
tail -n 30 "$HOME/.agents/auto-update.log"
```

The log is private; do not paste its contents publicly. Background Git disables
terminal prompts and configured Git and SSH askpass helpers. To stop automatic updates without interrupting
an active run or changing installed rules:

```sh
python3 "$HOME/.agents/agent-standards/auto_update.py" --disable
```

On Linux, use the host's existing user scheduler to run the same `install.py --update`
command periodically; this helper only registers macOS jobs.

## Concurrent changes

Only one installer can publish files at a time. If another installer holds the lock, wait for it to finish and retry. Existing installations require atomic file exchange on macOS or Linux. If your system lacks this operation, the installer stops without replacing the active file.

If an editor saves directly to the generated file during replacement, the installer checks the displaced file before updating the checkpoint. On a conflict, the newly generated rules are active, the checkpoint stays unchanged and the error identifies the saved edit in a private `install-*` directory. Compare that saved file with the active rules and copy any preferences you want to keep into `personal.md` before following recovery below. Keep the saved file until you verify the result.

### Recover saves from an open editor

Every successful replacement prints `Previous rules saved at` followed by a private path under `~/.agents/install-*/AGENTS.md`. An editor that opened the old file before installation can still write to that path after installation succeeds. The first install creates no recovery copy when there is no existing file.

Close editors and stop other writers that held the old file open. Compare the reported file with the active rules using the read-only `diff` command below. Paste the printed path when prompted. Exit code 1 means the files differ. Keep the file if the comparison fails.

```sh
printf 'Previous rules path: '
IFS= read -r previous
diff -u "$previous" "$HOME/.agents/AGENTS.md"
```

Keep these files private. Save any wanted edits in the appropriate source and verify the installed result. Only then can you remove the reviewed file and its empty directory. Cleanup is manual because a later install cannot tell whether an editor still has the old file open.

## Recover your changes

Run recovery when the installer reports untracked edits, missing rules or an
invalid checkpoint. Recovery uses the committed public rules and current
`~/.agents/personal.md`. It never publishes private text to Git, guesses which
untracked lines belong in private preferences or changes assistant links.

Close editors and stop other installers before recovery. If a background update
is active, wait for it to finish. From the clean checkout run:

```sh
python3 install.py --recover --dry-run
```

This read-only preview shows the exact proposed active rules changes. If the old
file contains CRLF line endings, invalid UTF-8 or terminal controls, the preview
uses escaped byte lines instead of printing those bytes directly. Keep the
output private. If you want to retain instructions that would be removed,
reconcile them in `~/.agents/personal.md` or, for intended shared changes, use the
normal Git review workflow. Use `--promote` first if your checkpoint is valid
and you want to promote edits.

Run the following to preview again and approve the recovery by typing `recover`:

```sh
python3 install.py --recover
```

The installer preserves the original active rules, checkpoint (even if invalid)
and private preferences in a private `~/.agents/recovery-*` directory. It then
installs the reviewed rules, rebuilds the checkpoint and verifies the result.
Expect `Current`. The previous active rules are also retained by the atomic
installation process so late editor saves are not lost. Unmatched instructions
remain in the backup, not in active rules. Cancellation leaves all files unchanged.
If any source changes during approval or backup, recovery stops without
publishing the preview. An interrupted publication may require running recovery
again; keep the printed backup and close writers before retrying.

For an old checkout that does not expose `--recover`, fetch the new installer
first from a clean local `main` branch. This only changes the Git checkout,
not the active instructions:

```sh
git -C "$HOME/.agents/agent-standards" pull --ff-only origin main &&
  python3 "$HOME/.agents/agent-standards/install.py" --recover
```

After recovery, use the usual `--update` or [enable automatic updates](#automatic-updates-on-macos).
Keep backups private. Remove them manually only after confirming the current
rules and checkpoint and closing editors that may still be writing the old file.

## Try promotion safely

Use this exercise to see which edits stay private and which enter Git. You need Git, Python 3.9 or later and a checkout containing this guide. Start at the checkout root in Bash or Zsh. Use the same terminal throughout and stop on unexpected errors. The exercise uses a temporary home and a local clone with its remote removed. It never pushes changes.

### Create a disposable installation

These commands copy the current commit, create sample preferences and install the combined rules. The `demo_rules` function sets a temporary home only for the installer. Expect `Installed`, then `Current`. If setup fails, stop and check the printed error before continuing.

```sh
demo=$(mktemp -d "${TMPDIR:-/tmp}/agent-demo.XXXXXXXX") &&
  git clone -q --no-local . "$demo/repo" &&
  git -C "$demo/repo" remote remove origin &&
  mkdir "$demo/.agents" &&
  printf '# Private\nUse blue.\n' > "$demo/.agents/personal.md"
printf 'Demo directory: %s\n' "$demo"
demo_rules() {
  HOME="${demo:?Create the demo first}" python3 "$demo/repo/install.py" "$@"
}
demo_rules
demo_rules --check
```

### Recover a private edit

Simulate an editor adding a line directly to the installed file. The next two installer commands **should fail**. The check detects the change and the normal install refuses to overwrite it. Run these commands individually if your shell exits on errors.

```sh
printf 'Use short headings.\n' >> "$demo/.agents/AGENTS.md"
demo_rules --check
demo_rules
```

Preview the change without writing anything. Look for `+Use short headings.` under `Private personal.md`. If a public diff appears, stop and inspect the private heading.

```sh
demo_rules --promote --dry-run
```

Apply the edit by typing `promote` at the prompt. The private file should contain both preferences, the check should print `Current` and Git should report no changes.

```sh
demo_rules --promote
```

After approval, verify the result.

```sh
cat "$demo/.agents/personal.md"
demo_rules --check
git -C "$demo/repo" status --short
```

### Promote a public edit

Insert a shared rule below the first heading in the demo's installed file. The preview should show only the public addition.

```sh
python3 - "$demo/.agents/AGENTS.md" <<'PY'
from pathlib import Path
import sys

rules = Path(sys.argv[1])
lines = rules.read_text().splitlines(keepends=True)
lines.insert(1, "Always verify the affected workflow.\n")
rules.write_text("".join(lines))
PY
demo_rules --promote --dry-run
```

Type `promote` to apply. Inspect the unstaged diff. It should contain the new rule and neither private preference.

```sh
demo_rules --promote
```

After approval, verify the result.

```sh
git -C "$demo/repo" --no-pager diff -- AGENTS.md
```

Commit only the demo's public file. Approve the second prompt with `promote` to record the commit in the demo checkpoint. Expect `Current` and a clean Git status.

```sh
git -C "$demo/repo" -c user.name=Demo -c user.email=demo@example.org \
  -c commit.gpgSign=false commit -m "Verify affected workflows" -- AGENTS.md
demo_rules --promote
```

After approval, verify the result.

```sh
demo_rules --check
git -C "$demo/repo" status --short
```

When finished, remove only the printed demo directory using your file manager. Close the terminal to discard the temporary function. For real edits, follow [Promote edits from installed rules](#promote-edits-from-installed-rules).

## Test the installer

From the repository root run `python3 -B -m unittest -v`. Tests use temporary homes and local Git repositories. They leave your installed rules unchanged.

### Installer integration tests

Install Skillshare v0.38.10 (or a compatible current release) on PATH and, on
Linux, Bubblewrap before running the standard-library test suite:

```sh
python3 -B -m unittest -q
```

The integration tests run the actual CLI using temporary homes, repositories
and XDG directories; they do not sync your real configuration.
