#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pillow>=11"]
# ///
"""Render a one-year GitHub recap card for the owner of GITHUB_TOKEN.

The token owner's view includes private and organization repositories, so the
card counts work that public-only services miss. Use a classic personal access
token with the `repo`, `read:org`, and `read:user` scopes.

    GITHUB_TOKEN=$(gh auth token) ./year_in_code.py --theme teal --out card.png

--theme takes a preset name or any #RRGGBB accent colour.

With --readme, the script also keeps the README block between the
`<!-- year-in-code:start year=YYYY -->` and `<!-- year-in-code:end -->` markers
on the current year. When the year in the marker is older than the current
year, it first renders the final card for each finished year into --archive-dir.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.message import Message
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

API = "https://api.github.com"
FONTS = Path(__file__).resolve().parent / "fonts"

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Peak local commit hour -> label shown above the commits-by-hour chart.
ARCHETYPES = [
    (range(5, 9), "Early Bird"),
    (range(9, 12), "Morning Shipper"),
    (range(12, 17), "Afternoon Builder"),
    (range(17, 21), "Evening Hacker"),
]

QUERY = """
query($from: DateTime!, $to: DateTime!, $mergedQuery: String!) {
  merged: search(query: $mergedQuery, type: ISSUE, first: 1) { issueCount }
  viewer {
    login
    name
    avatarUrl(size: 160)
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalRepositoriesWithContributedCommits
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount contributionLevel } }
      }
      commitContributionsByRepository(maxRepositories: 100) {
        contributions { totalCount }
        repository {
          nameWithOwner
          languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
            totalSize
            edges { size node { name } }
          }
        }
      }
    }
  }
}
"""


@dataclass
class Stats:
    year: int
    login: str
    name: str
    avatar: bytes
    commits: int
    merged_pull_requests: int
    repos: int
    contributions: int
    calendar: list[list[tuple[date, int, str]]]  # weeks of (day, count, level)
    longest_streak: int
    commits_by_month: list[int]
    commits_by_weekday: list[int]
    commits_by_hour: list[int]
    languages: list[tuple[str, float]]  # (name, share), descending


# ---------------------------------------------------------------- data


def request(url: str, token: str, body: dict | None = None) -> tuple[bytes, Message]:
    # URLs come from the GitHub API, including the avatar URL; refuse anything but HTTPS.
    if not url.startswith("https://"):
        raise SystemExit(f"refusing non-HTTPS URL {url!r}")
    req = urllib.request.Request(  # noqa: S310 - scheme checked above
        url,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "year-in-code",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - scheme checked above
        return resp.read(), resp.headers


def graphql(token: str, variables: dict) -> dict:
    raw, _ = request(f"{API}/graphql", token, {"query": QUERY, "variables": variables})
    payload = json.loads(raw)
    if payload.get("errors"):
        raise SystemExit(f"GitHub GraphQL error: {payload['errors']}")
    return payload["data"]


def scope_error(scopes: str | None) -> str | None:
    """Explain a classic token's missing scope; fine-grained tokens send no scope header."""
    if scopes is None:
        return None
    if {s.strip() for s in scopes.split(",")} & {"user", "read:user"}:
        return None
    return ("the token lacks the read:user scope, so GitHub hides your private contributions from it "
            "and the card would show public activity only. Add read:user to the token; its value stays the same.")


def viewer_login(token: str) -> str:
    raw, headers = request(f"{API}/user", token)
    if error := scope_error(headers.get("X-OAuth-Scopes")):
        raise SystemExit(error)
    return json.loads(raw)["login"]


def commit_times(token: str, repo: str, login: str, since: datetime, until: datetime) -> list[datetime]:
    """Author timestamps of the user's default-branch commits in one repository."""
    query = urllib.parse.urlencode({
        "author": login,
        "since": since.isoformat(),
        "until": until.isoformat(),
        "per_page": 100,
    })
    url: str | None = f"{API}/repos/{repo}/commits?{query}"
    times = []
    while url:
        raw, headers = request(url, token)
        times += [datetime.fromisoformat(c["commit"]["author"]["date"]) for c in json.loads(raw)]
        link = headers.get("Link", "")
        url = next((m.group(1) for m in re.finditer(r'<([^>]+)>; rel="next"', link)), None)
    return times


def longest_streak(days: list[tuple[date, int, str]]) -> int:
    best = run = 0
    for _, count, _ in days:
        run = run + 1 if count else 0
        best = max(best, run)
    return best


def fetch(token: str, year: int, tz: ZoneInfo) -> Stats:
    start = datetime(year, 1, 1, tzinfo=tz)
    end = min(datetime(year + 1, 1, 1, tzinfo=tz) - timedelta(seconds=1), datetime.now(tz))
    login = viewer_login(token)
    data = graphql(token, {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "mergedQuery": f"is:pr author:{login} merged:{start.isoformat()}..{end.isoformat()}",
    })
    viewer = data["viewer"]
    coll = viewer["contributionsCollection"]

    calendar = [
        [(date.fromisoformat(d["date"]), d["contributionCount"], d["contributionLevel"])
         for d in week["contributionDays"]]
        for week in coll["contributionCalendar"]["weeks"]
    ]
    by_repo = coll["commitContributionsByRepository"]

    weights: Counter[str] = Counter()
    for item in by_repo:
        langs = item["repository"]["languages"]
        for edge in langs["edges"]:
            weights[edge["node"]["name"]] += item["contributions"]["totalCount"] * edge["size"] / langs["totalSize"]
    total_weight = sum(weights.values())
    languages = [(name, w / total_weight) for name, w in weights.most_common()]

    with ThreadPoolExecutor(max_workers=8) as pool:
        batches = pool.map(
            lambda repo: commit_times(token, repo, login, start, end),
            [item["repository"]["nameWithOwner"] for item in by_repo],
        )
        local = [t.astimezone(tz) for batch in batches for t in batch]

    by_month, by_weekday, by_hour = [0] * 12, [0] * 7, [0] * 24
    for t in local:
        by_month[t.month - 1] += 1
        by_weekday[t.weekday()] += 1
        by_hour[t.hour] += 1

    avatar, _ = request(viewer["avatarUrl"], token)
    return Stats(
        year=year,
        login=viewer["login"],
        name=viewer["name"] or viewer["login"],
        avatar=avatar,
        commits=coll["totalCommitContributions"],
        merged_pull_requests=data["merged"]["issueCount"],
        repos=coll["totalRepositoriesWithContributedCommits"],
        contributions=coll["contributionCalendar"]["totalContributions"],
        calendar=calendar,
        longest_streak=longest_streak([d for week in calendar for d in week]),
        commits_by_month=by_month,
        commits_by_weekday=by_weekday,
        commits_by_hour=by_hour,
        languages=languages,
    )


def archetype(peak_hour: int) -> str:
    return next((label for hours, label in ARCHETYPES if peak_hour in hours), "Night Owl")


# ---------------------------------------------------------------- rendering

W, H, S = 1200, 630, 2  # layout units, scale factor for the saved PNG

THEMES = {
    "amber": "#FFB547",
    "teal": "#2DD4BF",
    "violet": "#A78BFA",
    "sky": "#60A5FA",
    "rose": "#FB7185",
    "green": "#4ADE80",
}


def mix(a: str, b: str, t: float) -> str:
    """Blend hex colour a toward b by fraction t."""
    ca, cb = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (a, b))
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(ca, cb, strict=True))


# Every colour on the card, keyed by the name users pass to --color.
COLOR_KEYS = {
    "background": "card background, and the fill inside the outlined year",
    "panel": "stat tile fill",
    "border": "stat tile outline",
    "text": "name, stat values, language names",
    "muted": "labels, captions, month and hour ticks",
    "accent": "default for every highlight key below that you do not set",
    "avatar-ring": "ring around the avatar",
    "year": "outline of the year",
    "commits": "commit count",
    "archetype": "peak-hour label",
    "heatmap-empty": "days without contributions, and the outline of days still to come",
    "heatmap-1": "lowest contribution quartile",
    "heatmap-2": "second contribution quartile",
    "heatmap-3": "third contribution quartile",
    "heatmap-4": "highest contribution quartile",
    "language-track": "empty part of each language bar",
    "language-1": "most used language",
    "language-2": "second language",
    "language-3": "third language",
    "language-4": "fourth language",
    "language-5": "fifth language",
    "hour-bar": "commits-by-hour bars",
    "hour-peak": "the peak hour's bar",
}
HEAT_KEYS = {
    "NONE": "heatmap-empty",
    "FIRST_QUARTILE": "heatmap-1",
    "SECOND_QUARTILE": "heatmap-2",
    "THIRD_QUARTILE": "heatmap-3",
    "FOURTH_QUARTILE": "heatmap-4",
}
HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}")
COLOR_ENTRY_RE = re.compile(r"\s*([a-z0-9-]+)\s*[=:]\s*[\"']?(#[0-9A-Fa-f]{6})[\"']?\s*")


def parse_colors(entries: list[str]) -> dict[str, str]:
    """Parse `key=#RRGGBB` entries; one argument may hold several, one per line."""
    colors = {}
    for line in (line for entry in entries for line in entry.splitlines()):
        if not line.strip():
            continue
        m = COLOR_ENTRY_RE.fullmatch(line)
        if not m:
            raise SystemExit(f"--color expects key=#RRGGBB, got {line.strip()!r}")
        if m.group(1) not in COLOR_KEYS:
            raise SystemExit(f"unknown colour {m.group(1)!r}; choose from {', '.join(COLOR_KEYS)}")
        colors[m.group(1)] = m.group(2).upper()
    return colors


def palette(accent: str, overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Monochrome palette built from one accent, with any per-key overrides applied on top."""
    o = overrides or {}
    accent = o.get("accent", accent)
    bg = o.get("background", "#0E1116")
    colors = {
        "background": bg,
        "panel": "#151A21",
        "border": "#2A313C",
        "text": "#E6EDF3",
        "muted": "#8B949E",
        "accent": accent,
        "avatar-ring": accent,
        "year": accent,
        "commits": accent,
        "archetype": accent,
        "heatmap-empty": "#1A1F27",
        "heatmap-1": mix(bg, accent, 0.28),
        "heatmap-2": mix(bg, accent, 0.52),
        "heatmap-3": mix(bg, accent, 0.78),
        "heatmap-4": mix(accent, "#FFFFFF", 0.25),
        "language-track": "#222831",
        **{f"language-{i}": mix(bg, accent, t) for i, t in enumerate((1, 0.86, 0.72, 0.6, 0.48), 1)},
        "hour-bar": "#3A414C",
        "hour-peak": accent,
    }
    return colors | o


@lru_cache
def font(name: str, size: int, weight: str | None = None) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONTS / name), size * S)
    if weight:
        f.set_variation_by_name(weight)
    return f


def display(size: int) -> ImageFont.FreeTypeFont:
    return font("ArchivoBlack-Regular.ttf", size)


def mono(size: int, weight: str = "Medium") -> ImageFont.FreeTypeFont:
    return font("JetBrainsMono[wght].ttf", size, weight)


def sans(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    return font("SpaceGrotesk[wght].ttf", size, weight)


class Canvas:
    """ImageDraw wrapper that takes coordinates in layout units."""

    def __init__(self, colors: dict[str, str]) -> None:
        self.colors = colors
        self.img = Image.new("RGB", (W * S, H * S), colors["background"])
        self.d = ImageDraw.Draw(self.img)

    def box(self, x0: float, y0: float, x1: float, y1: float, fill: str, r: float = 0,
            outline: str | None = None) -> None:
        self.d.rounded_rectangle((x0 * S, y0 * S, x1 * S, y1 * S), radius=r * S, fill=fill,
                                 outline=outline, width=S if outline else 0)

    def text(self, x: float, y: float, s: str, f: ImageFont.FreeTypeFont, fill: str,
             tracking: float = 0, anchor: str = "ls", stroke: str | None = None) -> None:
        if not tracking:
            self.d.text((x * S, y * S), s, font=f, fill=fill, anchor=anchor,
                        stroke_width=S if stroke else 0, stroke_fill=stroke)
            return
        if anchor[0] == "r":
            x -= self.width(s, f, tracking)
        for ch in s:
            self.d.text((x * S, y * S), ch, font=f, fill=fill, anchor="l" + anchor[1])
            x += f.getlength(ch) / S + tracking

    def width(self, s: str, f: ImageFont.FreeTypeFont, tracking: float = 0) -> float:
        return f.getlength(s) / S + tracking * max(len(s) - 1, 0)

    def fit(self, s: str, size: int, max_width: float, make=display) -> ImageFont.FreeTypeFont:
        while size > 10 and self.width(s, make(size)) > max_width:
            size -= 2
        return make(size)

    def label(self, x: float, y: float, s: str, anchor: str = "ls") -> None:
        self.text(x, y, s, mono(13, "Bold"), self.colors["muted"], tracking=1.2, anchor=anchor)


def hour_label(hour: int) -> str:
    return f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"


def render(stats: Stats, p: dict[str, str]) -> Image.Image:
    """Draw the card; `p` is a full palette from palette()."""
    c = Canvas(p)
    fg, muted = p["text"], p["muted"]

    # Header: avatar, name, and the year in outline.
    avatar = Image.open(io.BytesIO(stats.avatar)).convert("RGB").resize((72 * S, 72 * S))
    mask = Image.new("L", avatar.size, 0)
    ImageDraw.Draw(mask).ellipse((0, 0, *avatar.size), fill=255)
    c.img.paste(avatar, (40 * S, 40 * S), mask)
    c.d.ellipse((40 * S, 40 * S, 112 * S, 112 * S), outline=p["avatar-ring"], width=S * 2)
    c.text(130, 72, stats.name, sans(30), fg)
    c.text(130, 100, f"@{stats.login} · {stats.contributions:,} contributions", mono(15), muted)
    c.text(1160, 108, str(stats.year), display(80), p["background"], anchor="rs", stroke=p["year"])
    c.label(1160 - c.width(str(stats.year), display(80)) - 16, 104, "YEAR IN CODE", anchor="rs")

    # Full-width contribution heatmap, Sunday-first week columns, with the
    # rest of the year outlined so the grid always spans January to December.
    jan1, dec31 = date(stats.year, 1, 1), date(stats.year, 12, 31)
    first_sunday = jan1 - timedelta(days=(jan1.weekday() + 1) % 7)
    pitch = 1120 / ((dec31 - first_sunday).days // 7 + 1)
    levels = {day: level for week in stats.calendar for day, _, level in week}
    for offset in range((dec31 - jan1).days + 1):
        day = jan1 + timedelta(days=offset)
        x = 40 + (day - first_sunday).days // 7 * pitch
        y = 156 + ((day.weekday() + 1) % 7) * pitch
        if day in levels:
            c.box(x, y, x + pitch - 4, y + pitch - 4, p[HEAT_KEYS[levels[day]]], r=3)
        else:
            c.box(x, y, x + pitch - 4, y + pitch - 4, p["background"], r=3, outline=p["heatmap-empty"])
        if day.day == 1:
            c.text(x, 146, MONTHS[day.month - 1][:3], mono(12), muted)

    # Stat tiles.
    has_commits = any(stats.commits_by_month)
    month = max(range(12), key=stats.commits_by_month.__getitem__)
    weekday = max(range(7), key=stats.commits_by_weekday.__getitem__)
    tiles = [
        ("COMMITS", f"{stats.commits:,}", f"across {stats.repos} repos", p["commits"]),
        ("PULL REQUESTS", f"{stats.merged_pull_requests:,}", "merged", fg),
        ("LONGEST STREAK", str(stats.longest_streak), "days in a row", fg),
        ("BEST MONTH", MONTHS[month] if has_commits else "—",
         f"{stats.commits_by_month[month]:,} commits" if has_commits else "", fg),
        ("BEST DAY", WEEKDAY_NAMES[weekday] if has_commits else "—",
         f"{stats.commits_by_weekday[weekday]:,} commits" if has_commits else "", fg),
    ]
    tile_w = (1120 - 4 * 16) / len(tiles)
    for i, (label, value, sub, color) in enumerate(tiles):
        x = 40 + i * (tile_w + 16)
        c.box(x, 324, x + tile_w, 434, p["panel"], r=14, outline=p["border"])
        c.label(x + 18, 352, label)
        c.text(x + 18, 398, value, c.fit(value, 40, tile_w - 36, sans), color)
        c.text(x + 18, 420, sub, mono(13), muted)

    # Languages, bars scaled to the top language.
    c.label(40, 482, "LANGUAGES")
    top = stats.languages[:5]
    for i, (name, share) in enumerate(top):
        y = 508 + i * 20
        c.text(40, y, name, mono(14), fg)
        c.box(170, y - 10, 540, y - 2, p["language-track"], r=4)
        c.box(170, y - 10, 170 + max(8, 370 * share / top[0][1]), y - 2, p[f"language-{i + 1}"], r=4)
        c.text(600, y, f"{share * 100:.0f}%", mono(14), muted, anchor="rs")
    if not top:
        c.text(40, 508, "No commits yet", mono(14), muted)

    # Commits by local hour of day.
    c.label(680, 482, "COMMITS BY HOUR")
    peak = max(stats.commits_by_hour)
    if peak:
        hour = stats.commits_by_hour.index(peak)
        c.text(1160, 483, f"{archetype(hour)} · {hour_label(hour)}", sans(18), p["archetype"], anchor="rs")
    for h, n in enumerate(stats.commits_by_hour):
        x = 680 + h * 20
        bar = 4 + 68 * n / peak if peak else 4
        c.box(x, 572 - bar, x + 14, 572, p["hour-peak"] if peak and n == peak else p["hour-bar"], r=3)
        if h % 6 == 0:
            c.text(x, 592, hour_label(h).replace(" ", "").lower()[:-1], mono(11), muted)

    return c.img


# ---------------------------------------------------------------- README

BLOCK_RE = re.compile(r"<!-- year-in-code:start year=(\d{4}) -->.*?<!-- year-in-code:end -->", re.S)


def archive_path(archive_dir: Path, year: int) -> Path:
    return archive_dir / f"year-in-code-{year}.png"


def readme_block(year: int, image_url: str, archive_dir: Path, readme: Path) -> str:
    lines = [
        f"<!-- year-in-code:start year={year} -->",
        f'<img alt="My {year} on GitHub" src="{image_url}">',
    ]
    past = sorted(
        (int(m.group(1)), p) for p in archive_dir.glob("year-in-code-*.png")
        if (m := re.fullmatch(r"year-in-code-(\d{4})\.png", p.name))
    )
    if past:
        links = " · ".join(
            f"[{y}]({os.path.relpath(p, readme.parent)})" for y, p in reversed(past)
        )
        lines += ["", f"Past years: {links}"]
    lines.append("<!-- year-in-code:end -->")
    return "\n".join(lines)


def update_readme(readme: Path, year: int, image_url: str, archive_dir: Path,
                  render_year: Callable[[int], Image.Image]) -> None:
    """Archive each finished year the README block still shows, then point it at `year`."""
    text = readme.read_text()
    match = BLOCK_RE.search(text)
    if not match:
        raise SystemExit(f"{readme} has no <!-- year-in-code:start year=YYYY --> block")
    for past in range(int(match.group(1)), year):
        final = archive_path(archive_dir, past)
        if not final.exists():
            save(render_year(past), final)
    block = readme_block(year, image_url, archive_dir, readme)
    readme.write_text(text[: match.start()] + block + text[match.end():])


def save(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)
    print(f"wrote {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True, help="PNG path for the card")
    parser.add_argument("--year", type=int, help="year to render (default: current year in --tz)")
    parser.add_argument("--tz", default="UTC", help="IANA time zone for year bounds and commit hours")
    parser.add_argument("--theme", default="teal",
                        help=f"accent colour: one of {', '.join(THEMES)}, or a #RRGGBB hex value")
    parser.add_argument("--color", action="append", default=[], metavar="KEY=#RRGGBB",
                        help="override one component's colour; repeatable, and one value may hold several lines. "
                             f"Keys: {', '.join(COLOR_KEYS)}")
    parser.add_argument("--readme", type=Path, help="README whose year-in-code block to keep current")
    parser.add_argument("--archive-dir", type=Path, default=Path("archive"), help="where final yearly cards go")
    parser.add_argument("--image-url", help="URL the README block shows for the current card (required with --readme)")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN is not set")
    tz = ZoneInfo(args.tz)
    year = args.year or datetime.now(tz).year
    accent = THEMES.get(args.theme, args.theme)
    if not HEX_RE.fullmatch(accent):
        raise SystemExit(f"--theme must be one of {', '.join(THEMES)} or #RRGGBB, got {args.theme!r}")
    colors = palette(accent, parse_colors(args.color))

    if args.readme:
        if not args.image_url:
            raise SystemExit("--image-url is required with --readme")
        update_readme(args.readme, year, args.image_url, args.archive_dir,
                      lambda past: render(fetch(token, past, tz), colors))

    save(render(fetch(token, year, tz), colors), args.out)


if __name__ == "__main__":
    main()
