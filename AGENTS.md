# Agent notes

Architecture decisions live in `docs/adr/`. Read them before you reopen a settled design question, and add a record when a change picks between designs.

Check changes with `uv run ruff check` and `uv run pytest`. For workflow or `action.yml` changes, also run `uvx --from actionlint-py actionlint` and `uvx zizmor .`; pin every action to a commit hash with its version in a comment.
