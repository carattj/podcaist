import email.utils
import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from podcaist import config, frontmatter, podcast_rss, synthesize_audio

ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"


class RssBase(unittest.TestCase):
    def setUp(self):
        import shutil

        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-rss-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        site = self.tmp / "site"
        posts = site / "src" / "content" / "posts"
        audio = site / "public" / "audio"
        posts.mkdir(parents=True)
        audio.mkdir(parents=True)
        (site / "site.config.json").write_text(
            json.dumps(
                {
                    "siteUrl": "https://user.github.io/podcaist",
                    "title": "Podcaist",
                    "tagline": "t",
                    "author": "Tester",
                    "description": "A test feed.",
                    "language": "en-us",
                    "podcast": {
                        "title": "Podcaist Test",
                        "category": "Technology",
                        "explicit": False,
                        "ownerEmail": "t@example.com",
                    },
                    "hosts": {
                        "a": {"name": "Aria", "voice": "v-a"},
                        "b": {"name": "Miles", "voice": "v-b"},
                    },
                }
            )
        )
        self.posts_dir = posts
        self.audio_dir = audio
        self.settings = config.load(root=self.tmp)
        self._write_post("2026-11-28-trending-llama", "2026-11-28", "Llama day", "desc one", with_audio=True)
        self._write_post("2026-11-27-second-digest", "2026-11-27", "Second day", "desc two", with_audio=False)

    def _write_post(self, stem, date_str, title, description, with_audio):
        meta = {
            "title": title,
            "description": description,
            "pubDate": f"{date_str}T07:30:00Z",
            "tags": ["t"],
            "audio": f"{date_str}.mp3",
        }
        (self.posts_dir / f"{stem}.md").write_text(
            f"---\n{frontmatter.dump(meta)}\n---\n\n## Body\n", encoding="utf-8"
        )
        if with_audio:
            synthesize_audio._silence_chunk(
                self.settings.ffmpeg_bin, 1.5, self.audio_dir / f"{date_str}.mp3"
            )


class ScanEpisodesTest(RssBase):
    def test_scan_orders_newest_first(self):
        episodes = podcast_rss.scan_episodes(self.settings)
        self.assertEqual([e.date for e in episodes], ["2026-11-28", "2026-11-27"])
        self.assertEqual(episodes[0].slug, "2026-11-28-trending-llama")
        self.assertEqual(episodes[0].duration, "0:02")  # ~1.5s silence
        self.assertIsNone(episodes[1].audio_path)

    def test_pub_dates_parse(self):
        episodes = podcast_rss.scan_episodes(self.settings)
        self.assertEqual(str(episodes[0].pub_date.date()), "2026-11-28")


class PodcastRssTest(RssBase):
    def test_podcast_xml_structure(self):
        episodes = podcast_rss.scan_episodes(self.settings)
        xml = podcast_rss.build_podcast_rss(self.settings, episodes)
        podcast_rss.validate_xml(xml)
        root = ET.fromstring(xml)
        self.assertEqual(root.tag, "rss")
        channel = root.find("channel")
        self.assertEqual(channel.findtext("title"), "Podcaist Test")
        self.assertEqual(channel.findtext(f"{{{ITUNES}}}author"), "Tester")
        self.assertEqual(channel.find(f"{{{ITUNES}}}category").get("text"), "Technology")
        self.assertEqual(channel.findtext(f"{{{ITUNES}}}explicit"), "false")
        owner_email = channel.findtext(f"{{{ITUNES}}}owner/{{{ITUNES}}}email")
        self.assertEqual(owner_email, "t@example.com")

        items = channel.findall("item")
        self.assertEqual(len(items), 1)  # only episodes with audio
        item = items[0]
        self.assertEqual(item.findtext("title"), "Llama day")
        self.assertEqual(item.findtext("guid"), "podcaist-2026-11-28")
        enclosure = item.find("enclosure")
        self.assertEqual(
            enclosure.get("url"), "https://user.github.io/podcaist/audio/2026-11-28.mp3"
        )
        self.assertEqual(enclosure.get("type"), "audio/mpeg")
        self.assertGreater(int(enclosure.get("length")), 0)
        self.assertEqual(item.findtext(f"{{{ITUNES}}}duration"), "0:02")
        pub = email.utils.parsedate_to_datetime(item.findtext("pubDate"))
        self.assertEqual(pub.year, 2026)

    def test_blog_xml_structure(self):
        episodes = podcast_rss.scan_episodes(self.settings)
        xml = podcast_rss.build_blog_rss(self.settings, episodes)
        podcast_rss.validate_xml(xml)
        root = ET.fromstring(xml)
        items = root.findall("channel/item")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].findtext("title"), "Llama day")
        self.assertEqual(
            items[0].findtext("guid"), "https://user.github.io/podcaist/posts/2026-11-28-trending-llama"
        )

    def test_write_feeds(self):
        podcast_path, blog_path, n = podcast_rss.write_feeds(self.settings)
        self.assertEqual(n, 2)
        self.assertTrue(podcast_path.exists())
        self.assertTrue(blog_path.exists())
        self.assertEqual(podcast_path.parent.name, "public")


class EscapingTest(RssBase):
    def test_special_characters_survive(self):
        meta = {
            "title": 'Quotes & <angles> "here"',
            "description": "ampersand & stuff",
            "pubDate": "2026-11-26T07:30:00Z",
            "tags": ["t"],
            "audio": "2026-11-26.mp3",
        }
        (self.posts_dir / "2026-11-26-edgy.md").write_text(
            f"---\n{frontmatter.dump(meta)}\n---\n\n## Body\n", encoding="utf-8"
        )
        synthesize_audio._silence_chunk(
            self.settings.ffmpeg_bin, 1.0, self.audio_dir / "2026-11-26.mp3"
        )
        episodes = podcast_rss.scan_episodes(self.settings)
        xml = podcast_rss.build_podcast_rss(self.settings, episodes)
        podcast_rss.validate_xml(xml)  # must not raise
        root = ET.fromstring(xml)
        titles = [i.findtext("title") for i in root.findall("channel/item")]
        self.assertIn('Quotes & <angles> "here"', titles)


class EpisodeArtTest(RssBase):
    """Per-episode itunes:image is emitted only when the dated art file exists."""

    def _write_art(self, date_str: str) -> None:
        art_dir = self.tmp / "site" / "public" / "episodes"
        art_dir.mkdir(exist_ok=True)
        (art_dir / f"{date_str}.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")

    def test_item_has_image_when_art_exists(self):
        self._write_art("2026-11-28")
        episodes = podcast_rss.scan_episodes(self.settings)
        xml = podcast_rss.build_podcast_rss(self.settings, episodes)
        podcast_rss.validate_xml(xml)
        root = ET.fromstring(xml)
        items = {i.findtext("guid"): i for i in root.findall("channel/item")}
        art = items["podcaist-2026-11-28"].find(f"{{{ITUNES}}}image")
        self.assertIsNotNone(art)
        self.assertEqual(
            art.get("href"), "https://user.github.io/podcaist/episodes/2026-11-28.png"
        )

    def test_item_without_art_has_no_image_tag(self):
        episodes = podcast_rss.scan_episodes(self.settings)
        xml = podcast_rss.build_podcast_rss(self.settings, episodes)
        root = ET.fromstring(xml)
        item = [i for i in root.findall("channel/item") if i.findtext("guid") == "podcaist-2026-11-28"][0]
        self.assertIsNone(item.find(f"{{{ITUNES}}}image"))

    def test_episode_image_url_none_when_missing(self):
        episodes = podcast_rss.scan_episodes(self.settings)
        by_date = {e.date: e for e in episodes}
        self.assertIsNone(by_date["2026-11-27"].image_url)
        self.assertIsNone(by_date["2026-11-28"].image_url)


class WriteFeedsPodcastDisabledTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-rss-off-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        site = self.tmp / "site"
        posts = site / "src" / "content" / "posts"
        audio = site / "public" / "audio"
        posts.mkdir(parents=True)
        audio.mkdir(parents=True)
        (site / "site.config.json").write_text(
            json.dumps(
                {
                    "siteUrl": "https://user.github.io/podcaist",
                    "title": "Podcaist",
                    "tagline": "t",
                    "author": "Tester",
                    "description": "d",
                    "language": "en-us",
                    "podcast": {
                        "enabled": False,
                        "title": "Podcaist Test",
                        "category": "Technology",
                        "explicit": False,
                        "ownerEmail": "t@example.com",
                    },
                    "hosts": {"a": {"name": "Aria", "voice": "v"}, "b": {"name": "Miles", "voice": "v"}},
                }
            )
        )
        self.settings = config.load(root=self.tmp)
        self._write_post("2026-11-28-trending", "2026-11-28", "Llama day", "desc")
        self._audio("2026-11-28")

    def _write_post(self, stem, date_str, title, description):
        meta = {
            "title": title,
            "description": description,
            "pubDate": f"{date_str}T07:30:00Z",
            "tags": ["t"],
        }
        (self.tmp / "site/src/content/posts" / f"{stem}.md").write_text(
            f"---\n{frontmatter.dump(meta)}\n---\n\n## Body\n", encoding="utf-8"
        )

    def _audio(self, date_str):
        import shutil as _shutil

        if not _shutil.which("ffmpeg"):
            return
        synthesize_audio._silence_chunk(
            self.settings.ffmpeg_bin, 1.0, self.tmp / "site/public/audio" / f"{date_str}.mp3"
        )

    def test_podcast_feed_skipped_when_disabled(self):
        import shutil as _shutil

        podcast, blog, n = podcast_rss.write_feeds(self.settings)
        self.assertIsNone(podcast)
        self.assertTrue(blog.exists())
        self.assertFalse((self.tmp / "site/public/podcast.xml").exists())
        if _shutil.which("ffmpeg"):
            # disabled wins even when audio exists
            self.assertEqual(n, 1)

    def test_podcast_feed_written_when_enabled(self):
        import json as _json

        cfg_path = self.tmp / "site" / "site.config.json"
        cfg = _json.loads(cfg_path.read_text())
        cfg["podcast"]["enabled"] = True
        cfg_path.write_text(_json.dumps(cfg))
        import shutil as _shutil

        if not _shutil.which("ffmpeg"):
            self.skipTest("ffmpeg not available")
        settings = config.load(root=self.tmp)
        podcast, blog, n = podcast_rss.write_feeds(settings)
        self.assertIsNotNone(podcast)
        self.assertTrue(podcast.exists())


if __name__ == "__main__":
    unittest.main()
