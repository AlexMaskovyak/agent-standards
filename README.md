# Agent standards

[Read the engineering standards](AGENTS.md) for writing code, designing tests and reviewing changes across projects and coding assistants.

## Install on macOS or Linux

Edit private preferences in `~/.agents/personal.md`. The installer combines them with committed public standards in `~/.agents/AGENTS.md`. Without private preferences it installs only public rules. Direct edits to the generated file block subsequent installs until you [recover your changes](#recover-your-changes).

With Git and Python 3.9 or later, run these commands once. If you already have a checkout, skip the clone and replace `$HOME/.agents/agent-standards` with its actual path in every command, including updates. For an older checkout, follow the [one-time upgrade](#one-time-upgrade) first.

```sh
git clone https://github.com/AlexMaskovyak/agent-standards.git "$HOME/.agents/agent-standards"
python3 "$HOME/.agents/agent-standards/install.py"
```

Keep optional private rules in `~/.agents/personal.md`, outside the checkout. Run the installer again after editing them. It appends them to the installed copy. Keep that copy private. Hosted reviewers need the applicable project rules in their own checkout.

## Connect assistants once

Point each assistant at `~/.agents/AGENTS.md` once. The installer leaves client settings alone. For example, if Codex has no existing instructions, run these commands to create a link. If the link command fails, inspect the existing file and preserve any rules you need.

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

A successful install prints the commit and destination. Start a fresh session and ask which rules govern a rename. The reviewer should flag unnecessary refactors while enforcing standards on all changed work.

For checkout errors, inspect `git -C "$HOME/.agents/agent-standards" status -sb` and preserve local work before retrying. The installer checks for direct edits before fetching. A successful update can advance the checkout even if a later file write fails.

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

If the installer reports changed output or an invalid checkpoint, preserve the files first. The rules and checkpoint are replaced separately. An interruption between replacements can also cause a mismatch.

1. Close editors holding the active rules open and stop other installers. Start in the root of your clean agent-standards checkout, wherever you cloned it. If the active file is missing, restore it from a trusted backup first. These commands create a private backup and compare it with local sources. Keep the output private. Only `diff` exit code 1 means differences. Stop on any other error.

   ```sh
   checkout=$(pwd -P) &&
     test -f "$checkout/install.py" &&
     rules="$HOME/.agents" &&
     backup=$(mktemp -d "$rules/recovery.XXXXXXXX") &&
     cp "$rules/AGENTS.md" "$backup/" &&
     git -C "$checkout" show HEAD:AGENTS.md > "$backup/expected.md" &&
     (
       set -e
       if test -f "$rules/install-state.json"; then
         cp "$rules/install-state.json" "$backup/"
       fi
       if test -f "$rules/personal.md"; then
         printf '\n' >> "$backup/expected.md"
         cat "$rules/personal.md" >> "$backup/expected.md"
       fi
       diff -u "$backup/expected.md" "$backup/AGENTS.md"
     )
   ```

2. Review the differences and confirm the backup contains your original instructions. Save wanted private edits in `~/.agents/personal.md`. Keep shared changes in Git. Leave the active file unchanged.
3. In the same shell, run the following commands once. They build and check the replacement in the backup directory before replacing either live file. The final check should print `Current`. On failure, keep the backup and inspect the error. If only the rules were replaced, both versions are available. Restart from step 1 after fixing the error.

   ```sh
   (
     set -e
     : "${backup:?Run step 1 first}" "${checkout:?Run step 1 first}" "${rules:?Run step 1 first}"
     mkdir "$backup/.agents"
     if test -f "$rules/personal.md"; then
       cp "$rules/personal.md" "$backup/.agents/"
     fi
     HOME="$backup" python3 "$checkout/install.py"
     HOME="$backup" python3 "$checkout/install.py" --check
     cmp "$rules/AGENTS.md" "$backup/AGENTS.md"
     mv "$backup/.agents/AGENTS.md" "$rules/AGENTS.md"
     mv "$backup/.agents/install-state.json" "$rules/install-state.json"
     python3 "$checkout/install.py" --check
   )
   ```

## Test the installer

From the repository root run `python3 -B -m unittest -v`. Tests use temporary homes and local Git repositories. They leave your installed rules unchanged.
