import tempfile
import unittest
from pathlib import Path
from unittest import mock

from podcaist import investigate
from podcaist.config import Settings, Paths

TRENDS = {
    "models": [
        {"id": f"org/m{i}", "likes": i, "url": f"https://huggingface.co/org/m{i}"}
        for i in range(5)
    ],
    "datasets": [
        {"id": f"org/d{i}", "likes": i, "url": f"u"}
        for i in range(5)
    ],
    "spaces": [
        {"id": f"org/s{i}", "likes": i, "url": "u"}
        for i in range(5)
    ],
    "papers": [],
}


def make_settings(tmp: Path) -> Settings:
    return Settings(
        site_url="https://x.example",
        title="Podcaist",
        tagline="",
        author="T",
        description="d",
        language="en-us",
        podcast_title="P",
        podcast_category="Technology",
        podcast_explicit=False,
        podcast_owner_email="t@e.com",
        hosts={"a": {"name": "Kore", "voice": "Kore"}, "b": {"name": "Puck", "voice": "Puck"}},
        paths=Paths(root=tmp, site=tmp, posts=tmp / "posts", audio=tmp / "audio",
                    public=tmp / "public", data=tmp / "data"),
    )


class CleanCardTest(unittest.TestCase):
    def test_strips_badge_lines(self):
        raw = (
            "# Model\n"
            "[![badge](https://img.shields.io/badge/x-y-blue)](u)\n"
            "<img src=\"https://huggingface.co/badge/x\">\n"
            "Real content here.\n"
        )
        card = investigate.clean_card(raw)
        self.assertIn("# Model", card)
        self.assertIn("Real content here.", card)
        self.assertNotIn("img.shields.io", card)
        self.assertNotIn("<img", card)

    def test_truncates_to_budget(self):
        raw = "x" * 10000
        card = investigate.clean_card(raw)
        self.assertLessEqual(len(card), investigate.CARD_CHAR_BUDGET)

    def test_empty_card_is_empty_string(self):
        self.assertEqual(investigate.clean_card("[![b](https://img.shields.io/b)](u)"), "")


class ReadmeUrlTest(unittest.TestCase):
    def test_url_kinds(self):
        self.assertEqual(
            investigate._readme_url("models", "a/b"),
            "https://huggingface.co/a/b/raw/main/README.md",
        )
        self.assertEqual(
            investigate._readme_url("datasets", "a/b"),
            "https://huggingface.co/datasets/a/b/raw/main/README.md",
        )
        self.assertEqual(
            investigate._readme_url("spaces", "a/b"),
            "https://huggingface.co/spaces/a/b/raw/main/README.md",
        )


class FetchCardsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-inv-"))
        import shutil

        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.settings = make_settings(self.tmp)

    def test_fetches_top_three_of_each_kind_and_skips_404(self):
        calls = []

        def fake_get_text(url):
            calls.append(url)
            if "org/m1" in url or "org/d0" in url or "org/s2" in url:
                raise FileNotFoundError("404")
            return "# Card\n\nSome README content."

        with mock.patch.object(investigate.http, "get_text", fake_get_text):
            cards, skipped = investigate.fetch_cards(self.settings, TRENDS)

        # 3 models + 3 datasets + 3 spaces targeted; 3 of them 404
        self.assertEqual(len(cards), 6)
        self.assertEqual(len(skipped), 3)
        self.assertIn("org/m0", cards)
        self.assertIn("org/d2", cards)
        self.assertIn("org/s0", cards)
        self.assertIn("org/m1", skipped)
        self.assertTrue(all("# Card" in c for c in cards.values()))
        # only the TOP 3 of each pool are targeted (m3/m4/d3/d4/s3/s4 untouched)
        self.assertEqual(len(calls), 9)
        self.assertNotIn("org/m3", " ".join(calls))
        self.assertNotIn("org/s4", " ".join(calls))

    def test_empty_card_counts_as_skipped(self):
        def fake_get_text(url):
            return "[![b](https://img.shields.io/b)](u)"

        with mock.patch.object(investigate.http, "get_text", fake_get_text):
            cards, skipped = investigate.fetch_cards(self.settings, TRENDS)
        self.assertEqual(cards, {})
        self.assertEqual(len(skipped), 9)


if __name__ == "__main__":
    unittest.main()
