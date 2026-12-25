# Agent standards

[Read the engineering standards](AGENTS.md) for writing code, designing tests and reviewing changes across projects and coding assistants.

For example, a coordinator defines what a rejected write must leave untouched. The reviewer proves that with a test before implementation. The implementer makes the change. The coordinator checks both the stored result and the architecture.

## Retrieve a local copy

With Git installed, run these commands once from a directory where you want to keep the standards. They create a local checkout and display the revision.

```sh
git clone https://github.com/AlexMaskovyak/agent-standards.git
git -C agent-standards rev-parse HEAD
```

If the directory already exists, check its remote and local changes before updating. From the parent directory, these commands read the current configuration and working state.

```sh
git -C agent-standards remote get-url origin
git -C agent-standards status --short
```

Only update a clean checkout of this repository. The following command downloads and applies changes if the local history can advance without a merge.

```sh
git -C agent-standards pull --ff-only
```

If the update fails, preserve local edits and inspect the differing revisions before proceeding.

## Use the standards

Point each assistant's supported instruction file at the same reviewed copy of AGENTS.md. Keep personal settings outside the checkout. Give hosted reviewers access to project rules in the repository they review. They may have no access to local files.

Check a fresh session in a project without its own instructions. Ask it to identify the source of the rules and describe who writes the tests. Then check a project with its own constraints and confirm the assistant can identify both sources.
