from datetime import date
from pathlib import Path

import pytest
from PIL import Image

import year_in_code as yic


def days(counts: list[int]) -> list[tuple[date, int, str]]:
    return [(date(2026, 1, i + 1), n, "NONE") for i, n in enumerate(counts)]


def test_longest_streak_resets_on_empty_day():
    assert yic.longest_streak(days([1, 2, 0, 1, 1, 1, 0, 4])) == 3


def test_longest_streak_of_empty_year_is_zero():
    assert yic.longest_streak(days([0, 0, 0])) == 0


@pytest.mark.parametrize(
    ("hour", "label"),
    [(4, "Night Owl"), (5, "Early Bird"), (11, "Morning Shipper"), (12, "Afternoon Builder"),
     (20, "Evening Hacker"), (21, "Night Owl"), (0, "Night Owl")],
)
def test_archetype_boundaries(hour, label):
    assert yic.archetype(hour) == label


@pytest.mark.parametrize("scopes", [None, "repo, read:org, read:user", "user, repo", "read:user"])
def test_scope_error_accepts_tokens_that_can_see_private_contributions(scopes):
    assert yic.scope_error(scopes) is None


@pytest.mark.parametrize("scopes", ["repo, read:org", "", "repo, user:email"])
def test_scope_error_rejects_classic_tokens_without_read_user(scopes):
    assert "read:user" in yic.scope_error(scopes)


def test_mix_blends_each_channel():
    assert yic.mix("#000000", "#FFFFFF", 0.5) == "#808080"
    assert yic.mix("#102030", "#2DD4BF", 0) == "#102030"
    assert yic.mix("#102030", "#2DD4bf", 1) == "#2DD4BF"


def test_palette_covers_every_documented_key():
    assert set(yic.palette("#2DD4BF")) == set(yic.COLOR_KEYS)


def test_palette_accent_override_recolours_derived_keys_but_explicit_keys_win():
    p = yic.palette("#2DD4BF", {"accent": "#FF0000", "hour-peak": "#00FF00"})
    assert p["year"] == p["language-1"] == "#FF0000"
    assert p["heatmap-2"] == yic.mix(p["background"], "#FF0000", 0.52)
    assert p["hour-peak"] == "#00FF00"


def test_palette_background_override_rederives_heatmap():
    p = yic.palette("#2DD4BF", {"background": "#FFFFFF"})
    assert p["heatmap-1"] == yic.mix("#FFFFFF", "#2DD4BF", 0.28)


def test_parse_colors_accepts_lines_and_yaml_style_entries():
    entries = ["heatmap-4=#ff0000", "  language-1: '#00ff00'\n\nhour-peak : \"#0000FF\"  \n"]
    assert yic.parse_colors(entries) == {
        "heatmap-4": "#FF0000",
        "language-1": "#00FF00",
        "hour-peak": "#0000FF",
    }


@pytest.mark.parametrize(
    ("entry", "error"),
    [("heatmap-9=#FF0000", "unknown colour 'heatmap-9'"),
     ("year=#FFF", "expects key=#RRGGBB"),
     ("year=red", "expects key=#RRGGBB")],
)
def test_parse_colors_rejects_bad_entries(entry, error):
    with pytest.raises(SystemExit, match=error):
        yic.parse_colors([entry])


README = """# Me

<!-- year-in-code:start year={year} -->
old
<!-- year-in-code:end -->

Footer
"""


def blank(year: int) -> Image.Image:
    return Image.new("RGB", (4, 4), "#000000")


def test_update_readme_archives_every_finished_year(tmp_path: Path):
    readme = tmp_path / "README.md"
    readme.write_text(README.format(year=2024))
    archive = tmp_path / "archive"
    rendered = []

    yic.update_readme(readme, 2026, "https://example.com/card.png", archive,
                     lambda y: rendered.append(y) or blank(y))

    assert rendered == [2024, 2025]
    assert sorted(p.name for p in archive.iterdir()) == ["year-in-code-2024.png", "year-in-code-2025.png"]
    text = readme.read_text()
    assert "<!-- year-in-code:start year=2026 -->" in text
    assert '<img alt="My 2026 on GitHub" src="https://example.com/card.png">' in text
    assert "Past years: [2025](archive/year-in-code-2025.png) · [2024](archive/year-in-code-2024.png)" in text
    assert "old" not in text
    assert text.startswith("# Me\n") and text.endswith("Footer\n")


def test_update_readme_keeps_existing_archive(tmp_path: Path):
    readme = tmp_path / "README.md"
    readme.write_text(README.format(year=2025))
    archive = tmp_path / "archive"
    archive.mkdir()
    (archive / "year-in-code-2025.png").write_bytes(b"final")

    def fail(year: int) -> Image.Image:
        raise AssertionError(f"re-rendered {year}")

    yic.update_readme(readme, 2026, "https://example.com/card.png", archive, fail)

    assert (archive / "year-in-code-2025.png").read_bytes() == b"final"
    assert "year=2026" in readme.read_text()


def test_update_readme_same_year_has_no_past_years(tmp_path: Path):
    readme = tmp_path / "README.md"
    readme.write_text(README.format(year=2026))

    yic.update_readme(readme, 2026, "https://example.com/card.png", tmp_path / "archive", blank)

    assert "Past years" not in readme.read_text()
    assert not (tmp_path / "archive").exists()


def test_update_readme_requires_marker(tmp_path: Path):
    readme = tmp_path / "README.md"
    readme.write_text("# No block\n")
    with pytest.raises(SystemExit, match="no <!-- year-in-code:start"):
        yic.update_readme(readme, 2026, "https://example.com/card.png", tmp_path, blank)
