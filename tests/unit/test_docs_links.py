from pathlib import Path

import pytest

from scripts.check_docs_links import validate

ROOT = "https://github.com/harishkamathuk/signalforge/blob/develop/"


def make_site(site: Path, links: str) -> None:
    (site / "guide" / "nested").mkdir(parents=True)
    (site / "index.html").write_text('<h1 id="home">Home</h1>', encoding="utf-8")
    (site / "guide" / "index.html").write_text(links, encoding="utf-8")
    (site / "guide" / "nested" / "index.html").write_text(
        '<h1 id="details">Details</h1><a name="legacy"></a>', encoding="utf-8"
    )
    (site / "style.css").write_text("", encoding="utf-8")


def test_relative_nested_anchors_assets_and_candidate_mapping(tmp_path: Path) -> None:
    site = tmp_path / "site"
    make_site(
        site,
        '<link rel="stylesheet" href="../style.css">'
        '<a href="../#home">Home</a><a href="nested/?view=1#det%61ils">Read</a>'
        '<a href="/guide/nested/#legacy">Legacy anchor</a>'
        f'<a href="{ROOT}SECURITY.md">Policy</a>'
        '<a href="https://example.invalid/never-requested">External</a>',
    )
    (tmp_path / "SECURITY.md").touch()

    result = validate(site, tmp_path)

    assert not result.errors
    assert (result.pages, result.local, result.root, result.external) == (3, 4, 1, 1)


@pytest.mark.parametrize(
    ("markup", "error"),
    [
        ('<a href="../missing/">Missing page</a>', "missing local target"),
        ('<a href="../#missing">Missing fragment</a>', "missing anchor 'missing'"),
        ('<a href="nested/guide/">Bad nested path</a>', "missing local target"),
        (f'<a href="{ROOT}SECURTIY.md">Policy</a>', "missing candidate root document"),
        ('<script src="../absent.js"></script>', "missing local target"),
    ],
)
def test_invalid_generated_references(tmp_path: Path, markup: str, error: str) -> None:
    site = tmp_path / "site"
    make_site(site, markup)

    result = validate(site, tmp_path)

    assert len(result.errors) == 1
    assert result.errors[0].endswith(error)


def test_missing_build(tmp_path: Path) -> None:
    assert validate(tmp_path / "missing", tmp_path).errors == [
        f"{tmp_path / 'missing'}: missing generated index.html"
    ]
