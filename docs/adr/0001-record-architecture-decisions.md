# Record architecture decisions as short Markdown files in docs/adr

**Status:** Accepted, 2026-12-17

## Context

Design choices in this action, such as the data source, the image format, and the rollover rule, are not obvious from the code alone. Later contributors need the reasons before they change them.

## Decision

Each architecture decision gets a numbered file `docs/adr/NNNN-kebab-title.md` with Context, Decision, Alternatives, and Consequences sections, and a row in `docs/adr/README.md`. An accepted record is never rewritten; a new record supersedes it.

## Alternatives

- Design notes in the README: mixes user documentation with maintainer reasoning.
- No records: the reasons live only in commit messages and are hard to find.

## Consequences

Each design change costs a short document. Readers can find why the code works the way it does.
