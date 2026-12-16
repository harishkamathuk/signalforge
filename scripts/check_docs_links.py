"""Check rendered MkDocs links and anchors without network access."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

_SITE_ORIGIN = "https://docs.invalid"
_REPO_PREFIX = "/harishkamathuk/signalforge/blob/develop/"
_URL_ATTRIBUTES = {
    "a": "href",
    "area": "href",
    "link": "href",
    "script": "src",
    "img": "src",
    "source": "src",
    "iframe": "src",
}


class Page(HTMLParser):
    """Collect browser link destinations and anchor names from one HTML page."""

    def __init__(self) -> None:
        super().__init__()
        self.anchors: set[str] = set()
        self.references: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Record attributes used for local navigation or loading rendered assets."""
        values = dict(attrs)
        for anchor in (values.get("id"), values.get("name") if tag == "a" else None):
            if anchor:
                self.anchors.add(anchor)
        attribute = _URL_ATTRIBUTES.get(tag)
        destination = values.get(attribute) if attribute else None
        if destination and destination.strip():
            self.references.append(destination.strip())


@dataclass
class Validation:
    """Summary of a deterministic scan of one built site."""

    pages: int = 0
    local: int = 0
    root: int = 0
    external: int = 0
    errors: list[str] = field(default_factory=list)


def validate(site: Path, checkout: Path) -> Validation:
    """Check HTML destinations and canonical SignalForge root-document mappings."""
    result = Validation()
    pages: dict[Path, Page] = {}
    for html in sorted(site.rglob("*.html")):
        relative = html.relative_to(site)
        page = Page()
        page.feed(html.read_text(encoding="utf-8"))
        page.close()
        pages[relative] = page

    result.pages = len(pages)
    if Path("index.html") not in pages:
        result.errors.append(f"{site}: missing generated index.html")

    site_root = site.resolve()
    for source, page in pages.items():
        address = source.as_posix()
        if source.name == "index.html":
            address = address.removesuffix("index.html")
        for raw in page.references:
            target = urlsplit(urljoin(f"{_SITE_ORIGIN}/{address}", raw))
            destination = unquote(target.path)
            context = f"{source.as_posix()}: {raw}"
            root_document = destination.removeprefix(_REPO_PREFIX)
            if (
                target.netloc == "github.com"
                and destination.startswith(_REPO_PREFIX)
                and "/" not in root_document
                and root_document.lower().endswith(".md")
            ):
                result.root += 1
                document = checkout / root_document
                if not document.is_file():
                    result.errors.append(f"{context}: missing candidate root document")
                continue
            if target.scheme != "https" or target.netloc != "docs.invalid":
                result.external += 1
                continue

            result.local += 1
            local = site / destination.lstrip("/")
            if local.is_dir():
                local /= "index.html"
            local = local.resolve()
            if not local.is_relative_to(site_root):
                result.errors.append(f"{context}: local target escapes the site")
                continue
            if not local.is_file():
                result.errors.append(f"{context}: missing local target")
            elif target.fragment and local.suffix == ".html":
                anchor = unquote(target.fragment)
                if anchor not in pages[local.relative_to(site_root)].anchors:
                    result.errors.append(f"{context}: missing anchor {anchor!r}")
    return result


def main() -> int:
    """Report all failures and return a nonzero status if any were found."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=Path("site"))
    parser.add_argument("--checkout", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    result = validate(args.site, args.checkout)
    for problem in result.errors:
        print(problem, file=sys.stderr)
    print(
        f"{result.pages} HTML pages, {result.local} local references, "
        f"{result.root} root-document mappings, {result.external} external references skipped, "
        f"{len(result.errors)} errors"
    )
    return int(bool(result.errors))


if __name__ == "__main__":
    raise SystemExit(main())
