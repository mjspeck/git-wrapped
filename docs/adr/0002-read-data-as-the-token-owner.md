# Read activity as the token owner through GraphQL and REST

**Status:** Proposed, 2026-12-17

## Context

Hosted "wrapped" services read only public data, so they miss private and organization repositories. For one user, a public-only card showed Swift as the top language when most of their commits were in private Python and TypeScript repositories. The action runs inside the user's own repository, so it can use the user's own token.

## Decision

The action takes a classic personal access token with the `repo`, `read:org`, and `read:user` scopes. Without `read:user`, `contributionsCollection` reports the owner's private contributions only as `restrictedContributionsCount`, even when `repo` can read those repositories, so the script checks the classic token's `X-OAuth-Scopes` header and stops if `read:user` is missing. It reads the GraphQL `viewer.contributionsCollection` for the year's commits, contribution calendar, repositories, and per-repository language bytes. It counts merged pull requests with a GraphQL search. It reads commit timestamps from the REST commits API for each repository, which gives the hour-of-day, weekday, and month charts.

## Alternatives

- The workflow `GITHUB_TOKEN`: it belongs to the GitHub Actions app, not the user, so it cannot see the user's private contributions.
- A fine-grained token: it covers one resource owner, so it misses organization repositories.
- Cloning every repository and reading `git log`: needs far more time, disk, and network on every run, and the clone list still comes from the API.

## Consequences

The card matches the numbers on the user's GitHub profile, private work included. The user must create and rotate a broad token. GitHub counts only default-branch commits with a linked author email, and the REST commits API can return slightly fewer commits than the GraphQL total, so the timestamp charts reflect most commits rather than all of them.
