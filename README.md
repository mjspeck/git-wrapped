# Year in Code card

[![GitHub Marketplace](https://img.shields.io/badge/Marketplace-Year%20in%20Code%20card-blue?logo=github)](https://github.com/marketplace/actions/year-in-code-card)

Year in Code card is a GitHub Action that renders a yearly recap card of your GitHub activity and keeps your profile README on the current year. It reads your data with your own token, so the card counts private and organization repositories that public-only services miss. When a year ends, it saves that year's final card to an archive folder and links it from the README.

![Example card](docs/example.png)

The card shows:

- your commits and the number of repositories they landed in, plus total contributions;
- pull requests you authored that merged during the year;
- your longest daily contribution streak;
- your best month and best weekday by commit count;
- your top five languages, weighted by how much you committed to each repository;
- your commits by hour of day, with a label for your peak hour.

## Setup

1. Create a [classic personal access token](https://github.com/settings/tokens/new?scopes=repo,read:org,read:user&description=year-in-code) with the `repo`, `read:org`, and `read:user` scopes. Without `read:user`, GitHub hides your private contributions from the token even though `repo` can read the repositories, so the action stops with an error rather than publish a public-only card. If an organization uses SAML single sign-on, authorize the token for it. A fine-grained token covers only one owner, so it misses repositories outside that owner.
2. Save it as a repository secret in your profile repository:

   ```sh
   gh secret set YEAR_IN_CODE_TOKEN --repo <you>/<you>
   ```

3. Add an empty block for the current year to your README. The action fills it in:

   ```markdown
   <!-- year-in-code:start year=2026 -->
   <!-- year-in-code:end -->
   ```

4. Add `.github/workflows/year-in-code.yml`:

   ```yaml
   name: year-in-code

   on:
     schedule:
       - cron: "0 10 * * *"
     workflow_dispatch:

   permissions:
     contents: write

   concurrency: year-in-code

   jobs:
     update:
       runs-on: ubuntu-latest
       timeout-minutes: 15
       steps:
         - uses: actions/checkout@v7

         - uses: mjspeck/year-in-code@v1
           with:
             token: ${{ secrets.YEAR_IN_CODE_TOKEN }}
             theme: teal
             timezone: America/Los_Angeles
             output: dist/year-in-code.png
             readme: README.md
             image-url: https://raw.githubusercontent.com/${{ github.repository }}/year-in-code/year-in-code.png

         - name: Publish the current card to the year-in-code branch
           uses: crazy-max/ghaction-github-pages@v5
           with:
             target_branch: year-in-code
             build_dir: dist
           env:
             GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}

         - name: Commit README and archive changes
           run: |
             git add README.md
             if [ -d archive ]; then git add archive; fi
             if git diff --cached --quiet; then exit 0; fi
             git config user.name "github-actions[bot]"
             git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
             git commit -m "Update year-in-code README block"
             git push
   ```

5. Run the workflow once from the Actions tab, or with `gh workflow run year-in-code.yml`.

The daily card goes to its own `year-in-code` branch, which the publish step replaces on each run. Your default branch gets a commit only when the year changes.

## Inputs

| Input | Default | Description |
| --- | --- | --- |
| `token` | required | Classic personal access token. The card shows what this token's owner can see. |
| `output` | `year-in-code.png` | Path for the rendered PNG. |
| `theme` | `teal` | Accent colour: `teal`, `violet`, `sky`, `rose`, `green`, or `amber`, or any `#RRGGBB` hex code. |
| `colors` | empty | Per-component colour overrides, one `key=#RRGGBB` per line. See [Colours](#colours). |
| `timezone` | `UTC` | IANA time zone for year boundaries and commit hours. |
| `year` | current year | Year to render. |
| `readme` | empty | README with a year-in-code block to keep on the current year. Leave empty to only render. |
| `image-url` | empty | URL the README block shows for the current card. Required with `readme`. |
| `archive-dir` | `archive` | Directory for each finished year's final card. |

## Colours

By default the card is monochrome: `theme` picks one accent, and the heatmap, language bars, and highlights are shades of it. To use other colours, set any component with the `colors` input. Keys you leave out keep their theme colour.

```yaml
- uses: mjspeck/year-in-code@v1
  with:
    token: ${{ secrets.YEAR_IN_CODE_TOKEN }}
    theme: violet
    colors: |
      language-1=#3572A5
      language-2=#3178C6
      language-3=#F1E05A
      hour-peak=#F97316
```

Locally, pass `--color key=#RRGGBB` once per key.

| Key | Component |
| --- | --- |
| `background` | Card background, and the fill inside the outlined year |
| `panel` | Stat tile fill |
| `border` | Stat tile outline |
| `text` | Name, stat values, language names |
| `muted` | Labels, captions, month and hour ticks |
| `accent` | Default for every highlight key below that you do not set; overrides `theme` |
| `avatar-ring` | Ring around the avatar |
| `year` | Outline of the year |
| `commits` | Commit count |
| `archetype` | Peak-hour label |
| `heatmap-empty` | Days without contributions, and the outline of days still to come |
| `heatmap-1` … `heatmap-4` | Contribution quartiles, lowest to highest |
| `language-track` | Empty part of each language bar |
| `language-1` … `language-5` | Language bars, most used first |
| `hour-bar` | Commits-by-hour bars |
| `hour-peak` | The peak hour's bar |

The heatmap quartiles and language bars are blends of `accent` into `background`, so setting either of those keys re-derives them.

## Year rollover

The README block records the year it shows. On the first run of a new year, the action renders the final card for each year between that one and the current year into `archive/year-in-code-YYYY.png`. It then points the block at the new year and adds a "Past years" line that links the archived cards. A missed run on New Year's Day is fine: the next run archives every finished year it finds.

## Run it locally

You need [uv](https://docs.astral.sh/uv/). The script declares its own dependencies:

```sh
GITHUB_TOKEN=$(gh auth token) ./year_in_code.py --theme violet --tz America/Los_Angeles --out card.png
GITHUB_TOKEN=$(gh auth token) ./year_in_code.py --theme '#F97316' --year 2025 --out card-2025.png
```

Run the tests with `uv run pytest` and the linter with `uv run ruff check`.

## Data sources and limits

- Commits, repositories, contributions, the streak, and languages come from the GraphQL `contributionsCollection`. These are the numbers on your GitHub profile. GitHub counts a commit only after it reaches a repository's default branch, and only if its author email is linked to your account.
- Merged pull requests come from a search for `is:pr author:<you> merged:<year>`.
- Best month, best weekday, and commits by hour use commit timestamps from the REST commits API, converted to `timezone`. That API can return slightly fewer commits than the GraphQL total, so these charts reflect most of your commits rather than all of them.
- Languages weight each repository's language byte counts by your commits there.

## Licence

The code is MIT licensed. The fonts in `fonts/` (Archivo Black, JetBrains Mono, Space Grotesk) are under the SIL Open Font License; see the `OFL-*.txt` files.
