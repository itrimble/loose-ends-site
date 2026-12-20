"""Checks the static site as it is served: nothing missing, nothing from anywhere else, and no promises it can't keep."""
import json
import os
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

ROOT = Path(os.environ.get("SITE_DIR", Path(__file__).resolve().parents[1]))
HOST = "loose-ends.remnantsecurity.com"
PAGES = {"/": ROOT / "index.html", "/guide/": ROOT / "guide/index.html"}
LOADS = {("img", "src"), ("script", "src"), ("source", "src"), ("video", "src"), ("video", "poster"), ("iframe", "src"), ("audio", "src")}


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags, self.ids = [], set()
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if "id" in attrs:
            self.ids.add(attrs["id"])

    def loaded(self):
        """Everything the browser fetches without being asked."""
        for tag, attrs in self.tags:
            for name, value in attrs.items():
                if (tag, name) in LOADS and value:
                    yield value
                if name == "srcset":
                    yield from (part.split()[0] for part in value.split(",") if part.strip())
            if tag == "link" and set(attrs.get("rel", "").split()) & {"stylesheet", "icon", "apple-touch-icon", "preload", "modulepreload", "manifest"}:
                yield attrs["href"]


def file_for(path):
    target = ROOT / unquote(path).lstrip("/")
    return target / "index.html" if path.endswith("/") else target


class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = {url: file.read_text() for url, file in PAGES.items()}
        cls.pages = {url: Page(text) for url, text in cls.text.items()}

    def test_address(self):
        self.assertEqual((ROOT / "CNAME").read_text().strip(), HOST)
        self.assertTrue((ROOT / ".nojekyll").exists())

    def test_nothing_loads_from_anywhere_else(self):
        for url, page in self.pages.items():
            for link in page.loaded():
                where = urlparse(urljoin(f"https://{HOST}{url}", link))
                self.assertEqual(where.netloc, HOST, f"{url} loads {link}")
                self.assertTrue(file_for(where.path).is_file(), f"{url} needs {link}")
        for sheet in ROOT.rglob("*.css"):
            for link in re.findall(r"url\(\s*['\"]?([^'\")]+)", sheet.read_text()):
                if not link.startswith("data:"):
                    where = urlparse(urljoin(f"https://{HOST}/{sheet.relative_to(ROOT).as_posix()}", link))
                    self.assertEqual(where.netloc, HOST, link)
                    self.assertTrue(file_for(where.path).is_file(), link)

    def test_links_on_this_site_go_somewhere(self):
        for url, page in self.pages.items():
            for tag, attrs in page.tags:
                if tag != "a" or not attrs.get("href"):
                    continue
                where = urlparse(urljoin(f"https://{HOST}{url}", attrs["href"]))
                if where.netloc != HOST:
                    continue
                self.assertTrue(file_for(where.path).is_file(), attrs["href"])
                if where.fragment and where.path in self.pages:
                    self.assertIn(where.fragment, self.pages[where.path].ids, attrs["href"])

    def test_pictures_and_clips_are_described(self):
        for url, page in self.pages.items():
            for tag, attrs in page.tags:
                if tag == "img":
                    self.assertIn("alt", attrs, f"{url}: {attrs.get('src')}")
                if tag == "video":
                    self.assertTrue(attrs.get("aria-label"), f"{url}: {attrs.get('poster')}")
                if url == "/guide/" and tag in ("img", "video"):
                    self.assertGreater(int(attrs["width"]) * int(attrs["height"]), 0)

    def test_guide_shows_every_step(self):
        clips = [a["poster"] for t, a in self.pages["/guide/"].tags if t == "video"]
        for name in ("setup", "today", "birds-eye", "tick", "update", "reminder", "hide", "../media/session"):
            self.assertIn(f"{name}-poster.webp", clips)
        guide = self.text["/guide/"]
        self.assertEqual(guide.count("<figure"), guide.count("<figcaption"))

    def test_it_says_it_is_not_released(self):
        for url, text in self.text.items():
            self.assertIn("in development", text.lower(), url)
            for shop in ("apps.apple.com", "testflight.apple.com", "gumroad.com", "/releases/download"):
                self.assertNotIn(shop, text, url)
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', self.text["/"], re.S):
            json.loads(block)

    def test_one_version_everywhere(self):
        for url, text in self.text.items():
            self.assertEqual(set(re.findall(r"[Vv]ersion (\d+\.\d+)", text)), {"0.10"}, url)


if __name__ == "__main__":
    unittest.main()
