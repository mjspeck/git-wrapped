from datetime import date
from pathlib import Path

import pytest
from PIL import Image

import git_wrapped as gw


def days(counts: list[int]) -> list[tuple[date, int, str]]:
    return [(date(2026, 1, i + 1), n, "NONE") for i, n in enumerate(counts)]


def test_longest_streak_resets_on_empty_day():
    assert gw.longest_streak(days([1, 2, 0, 1, 1, 1, 0, 4])) == 3


def test_longest_streak_of_empty_year_is_zero():
    assert gw.longest_streak(days([0, 0, 0])) == 0


@pytest.mark.parametrize(
    ("hour", "label"),
    [(4, "Night Owl"), (5, "Early Bird"), (11, "Morning Shipper"), (12, "Afternoon Builder"),
     (20, "Evening Hacker"), (21, "Night Owl"), (0, "Night Owl")],
)
def test_archetype_boundaries(hour, label):
    assert gw.archetype(hour) == label


def test_mix_blends_each_channel():
    assert gw.mix("#000000", "#FFFFFF", 0.5) == "#808080"
    assert gw.mix("#102030", "#2DD4BF", 0) == "#102030"
    assert gw.mix("#102030", "#2DD4bf", 1) == "#2DD4BF"


README = """# Me

<!-- git-wrapped:start year={year} -->
old
<!-- git-wrapped:end -->

Footer
"""


def blank(year: int) -> Image.Image:
    return Image.new("RGB", (4, 4), "#000000")


def test_update_readme_archives_every_finished_year(tmp_path: Path):
    readme = tmp_path / "README.md"
    readme.write_text(README.format(year=2024))
    archive = tmp_path / "archive"
    rendered = []

    gw.update_readme(readme, 2026, "https://example.com/card.png", archive,
                     lambda y: rendered.append(y) or blank(y))

    assert rendered == [2024, 2025]
    assert sorted(p.name for p in archive.iterdir()) == ["git-wrapped-2024.png", "git-wrapped-2025.png"]
    text = readme.read_text()
    assert "<!-- git-wrapped:start year=2026 -->" in text
    assert '<img alt="My 2026 on GitHub" src="https://example.com/card.png">' in text
    assert "Past years: [2025](archive/git-wrapped-2025.png) · [2024](archive/git-wrapped-2024.png)" in text
    assert "old" not in text
    assert text.startswith("# Me\n") and text.endswith("Footer\n")


def test_update_readme_keeps_existing_archive(tmp_path: Path):
    readme = tmp_path / "README.md"
    readme.write_text(README.format(year=2025))
    archive = tmp_path / "archive"
    archive.mkdir()
    (archive / "git-wrapped-2025.png").write_bytes(b"final")

    def fail(year: int) -> Image.Image:
        raise AssertionError(f"re-rendered {year}")

    gw.update_readme(readme, 2026, "https://example.com/card.png", archive, fail)

    assert (archive / "git-wrapped-2025.png").read_bytes() == b"final"
    assert "year=2026" in readme.read_text()


def test_update_readme_same_year_has_no_past_years(tmp_path: Path):
    readme = tmp_path / "README.md"
    readme.write_text(README.format(year=2026))

    gw.update_readme(readme, 2026, "https://example.com/card.png", tmp_path / "archive", blank)

    assert "Past years" not in readme.read_text()
    assert not (tmp_path / "archive").exists()


def test_update_readme_requires_marker(tmp_path: Path):
    readme = tmp_path / "README.md"
    readme.write_text("# No block\n")
    with pytest.raises(SystemExit, match="no <!-- git-wrapped:start"):
        gw.update_readme(readme, 2026, "https://example.com/card.png", tmp_path, blank)
