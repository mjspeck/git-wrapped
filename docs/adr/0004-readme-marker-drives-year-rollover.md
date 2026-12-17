# The README marker's year drives the yearly archive

**Status:** Proposed, 2026-12-17

## Context

The card covers one calendar year. When the year changes, the README must move to the new year, and the finished year's card must be kept. A scheduled workflow can miss runs, so the rollover cannot depend on running on 1 January.

## Decision

The README block starts with `<!-- year-in-code:start year=YYYY -->`, which records the year the README shows. On each run, the script compares that year with the current year in the configured time zone. It renders a final card for every finished year that has no file in the archive directory, then rewrites the block for the current year and links the archived cards. The daily card goes to a separate branch that the workflow replaces on each run, so the default branch changes only at rollover.

## Alternatives

- Archive when the run date is 1 January: a missed run skips that year's archive.
- A separate state file: one more file to keep in sync with the README.
- Commit the daily card to the default branch: adds a binary commit every day and grows the repository.

## Consequences

Rollover is idempotent and recovers from missed runs. The README must contain the marker before the first run. The archived card is rendered after the year ends, so it reflects data as of that run, including late-merged commits from the past year.
