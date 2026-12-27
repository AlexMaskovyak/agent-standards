# Agent standards

[Read the engineering standards](AGENTS.md) for writing code, designing tests and reviewing changes across projects and coding assistants.

## Install on macOS or Linux

With Git and a POSIX shell, run these commands once. They create a checkout and write the current commit's rules to `~/.agents/AGENTS.md`. If you already have this checkout, skip the clone. If it predates the installer, first run `git -C "$HOME/.agents/agent-standards" pull --ff-only origin main` on a clean `main` branch.

```sh
git clone https://github.com/AlexMaskovyak/agent-standards.git "$HOME/.agents/agent-standards"
"$HOME/.agents/agent-standards/install"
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

For T3, check each provider's configured home. For Codex, use the link above in that home instead of the default `~/.codex`. For Claude Code using the same home, the existing import applies. Check a fresh session for each provider after setup.

## Apply updates

GitHub merges do not update your machine automatically. Run this command from any directory to fetch and install the latest `origin/main` from a clean local `main` branch.

```sh
"$HOME/.agents/agent-standards/install" --update
```

A successful install prints the commit and destination. Start a fresh session and ask which rules govern a rename. The reviewer should flag unnecessary refactors while enforcing standards on all changed work.

If installation fails, the previous rules remain active. Check the error and run `git -C "$HOME/.agents/agent-standards" status -sb`. Preserve local changes and resolve any divergent history before retrying. Restore missing private rules from your backup. If the destination contains separate instructions, preserve them outside the checkout before moving the file aside and retrying.
