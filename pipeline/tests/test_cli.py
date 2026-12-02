import json
import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from podcaist import cli, config, podcast_rss

SITE_CONFIG = {
    "siteUrl": "https://user.github.io/podcaist",
    "title": "Podcaist",
    "tagline": "t",
    "author": "Tester",
    "description": "d",
    "language": "en-us",
    "podcast": {"title": "Podcaist Test", "category": "Technology", "explicit": False, "ownerEmail": "t@e.com"},
    "hosts": {"a": {"name": "Aria", "voice": "v-a"}, "b": {"name": "Miles", "voice": "v-b"}},
}

SITE_CONFIG_LITE = {
    "siteUrl": "https://user.github.io/podcaist",
    "title": "Podcaist",
    "tagline": "t",
    "author": "Tester",
    "description": "d",
    "language": "en-us",
    "podcast": {"enabled": False, "title": "Podcaist Test", "category": "Technology", "explicit": False, "ownerEmail": "t@e.com"},
    "hosts": {"a": {"name": "Aria", "voice": "v-a"}, "b": {"name": "Miles", "voice": "v-b"}},
}


class EndToEndTest(unittest.TestCase):
    """Offline dry-run: generate -> idempotency -> artifacts."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-e2e-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        site = self.tmp / "site"
        (site / "src" / "content" / "posts").mkdir(parents=True)
        (site / "public" / "audio").mkdir(parents=True)
        (site / "site.config.json").write_text(json.dumps(SITE_CONFIG))
        self.old_root = os.environ.pop("PODCAIST_ROOT", None)
        os.environ["PODCAIST_ROOT"] = str(self.tmp)

    def tearDown(self):
        if self.old_root is None:
            os.environ.pop("PODCAIST_ROOT", None)
        else:
            os.environ["PODCAIST_ROOT"] = self.old_root

    def test_full_dry_run(self):
        rc = cli.main(["generate", "--dry-run", "--date", "2026-11-30"])
        self.assertEqual(rc, 0)

        posts = list((self.tmp / "site/src/content/posts").glob("2026-11-30-*.md"))
        self.assertEqual(len(posts), 1)
        post = posts[0].read_text()
        self.assertIn("title:", post)
        self.assertIn("2026-11-30.mp3", post)

        audio = self.tmp / "site/public/audio/2026-11-30.mp3"
        self.assertTrue(audio.exists())
        self.assertGreater(audio.stat().st_size, 100)

        art = self.tmp / "site/public/episodes/2026-11-30.png"
        self.assertTrue(art.exists())
        self.assertGreater(art.stat().st_size, 5_000)

        pack_file = self.tmp / "pipeline/data/pack-2026-11-30.json"
        pack = json.loads(pack_file.read_text())
        self.assertEqual(pack["date"], "2026-11-30")
        self.assertTrue(pack["post_url_slug"])

        trends_file = self.tmp / "pipeline/data/trends-2026-11-30.json"
        trends = json.loads(trends_file.read_text())
        self.assertIn("models", trends)

        podcast = self.tmp / "site/public/podcast.xml"
        root = ET.fromstring(podcast.read_text())
        items = root.findall("channel/item")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].findtext("guid"), "podcaist-2026-11-30")
        itunes_img = items[0].find(
            "{http://www.itunes.com/dtds/podcast-1.0.dtd}image"
        )
        self.assertIsNotNone(itunes_img)
        self.assertEqual(
            itunes_img.get("href"),
            "https://user.github.io/podcaist/episodes/2026-11-30.png",
        )

        blog = self.tmp / "site/public/blog.xml"
        self.assertTrue(blog.exists())

    def test_idempotent_rerun(self):
        self.assertEqual(cli.main(["generate", "--dry-run", "--date", "2026-11-30"]), 0)
        self.assertEqual(cli.main(["generate", "--dry-run", "--date", "2026-11-30"]), 0)
        posts = list((self.tmp / "site/src/content/posts").glob("2026-11-30-*.md"))
        self.assertEqual(len(posts), 1)

    def test_tts_failure_publishes_post_without_episode(self):
        # podcast enabled (SITE_CONFIG default) + broken ffmpeg -> synthesis
        # fails -> resilience: the post still publishes, audioless
        old = os.environ.get("FFMPEG_BIN")
        os.environ["FFMPEG_BIN"] = "not-a-real-ffmpeg-xyz"
        self.addCleanup(os.environ.pop, "FFMPEG_BIN", None)
        if old is not None:
            self.addCleanup(os.environ.__setitem__, "FFMPEG_BIN", old)
        self.assertEqual(cli.main(["generate", "--dry-run", "--date", "2026-11-30"]), 0)

        posts = list((self.tmp / "site/src/content/posts").glob("2026-11-30-*.md"))
        self.assertEqual(len(posts), 1)
        post = posts[0].read_text()
        self.assertNotIn("audio:", post)  # no audio front-matter -> no player, feeds guard

        self.assertFalse((self.tmp / "site/public/audio/2026-11-30.mp3").exists())
        self.assertFalse((self.tmp / "site/public/episodes/2026-11-30.png").exists())
        # blog feed still publishes the post; podcast feed has no episode
        blog = ET.fromstring((self.tmp / "site/public/blog.xml").read_text())
        self.assertEqual(len(blog.findall("channel/item")), 1)
        self.assertFalse((self.tmp / "site/public/podcast.xml").exists())


class ConfigTest(unittest.TestCase):
    def test_load_reads_site_config_and_env(self):
        tmp = Path(tempfile.mkdtemp(prefix="podcaist-cfg-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        site = tmp / "site"
        site.mkdir()
        (site / "site.config.json").write_text(json.dumps(SITE_CONFIG))
        old = {
            k: os.environ.get(k)
            for k in ("PODCAIST_ROOT", "GEMINI_API_KEY")
        }
        os.environ["PODCAIST_ROOT"] = str(tmp)
        os.environ["GEMINI_API_KEY"] = "g-test"
        try:
            settings = config.load()
            self.assertEqual(settings.site_url, "https://user.github.io/podcaist")
            self.assertEqual(settings.gemini_key, "g-test")
            self.assertEqual(settings.paths.root, tmp)
            self.assertEqual(settings.audio_url("2026-11-30"), "https://user.github.io/podcaist/audio/2026-11-30.mp3")
            self.assertEqual(
                settings.post_url("2026-11-30-x"),
                "https://user.github.io/podcaist/posts/2026-11-30-x",
            )
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_missing_site_config_raises(self):
        tmp = Path(tempfile.mkdtemp(prefix="podcaist-cfg2-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with self.assertRaises(config.ConfigError):
            config.load(root=tmp)

    def test_digest_model_precedence(self):
        def make_config(tmp: Path, body: dict) -> None:
            site = tmp / "site"
            site.mkdir(parents=True, exist_ok=True)
            base = json.loads(json.dumps(SITE_CONFIG))
            base.update(body)
            (site / "site.config.json").write_text(json.dumps(base))

        old = {
            k: os.environ.get(k)
            for k in ("PODCAIST_ROOT", "PODCAIST_GEMINI_MODEL", "PODCAIST_GEMINI_FALLBACK")
        }
        os.environ.pop("PODCAIST_GEMINI_MODEL", None)
        os.environ.pop("PODCAIST_GEMINI_FALLBACK", None)
        try:
            tmp = Path(tempfile.mkdtemp(prefix="podcaist-cfg3-"))
            self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
            make_config(tmp, {"digest": {"gemini_model": "file-model", "fallback_model": "file-fallback"}})
            os.environ["PODCAIST_ROOT"] = str(tmp)
            settings = config.load()
            self.assertEqual(settings.gemini_model, "file-model")
            self.assertEqual(settings.gemini_fallback_model, "file-fallback")

            os.environ["PODCAIST_GEMINI_MODEL"] = "env-model"
            settings = config.load()
            self.assertEqual(settings.gemini_model, "env-model")
            self.assertEqual(settings.gemini_fallback_model, "file-fallback")

            os.environ.pop("PODCAIST_ROOT", None)
            tmp2 = Path(tempfile.mkdtemp(prefix="podcaist-cfg4-"))
            self.addCleanup(shutil.rmtree, tmp2, ignore_errors=True)
            make_config(tmp2, {})  # no digest section -> defaults
            os.environ["PODCAIST_ROOT"] = str(tmp2)
            os.environ.pop("PODCAIST_GEMINI_MODEL", None)
            settings = config.load()
            self.assertEqual(settings.gemini_model, "gemini-3.8-flash")
            self.assertEqual(settings.gemini_fallback_model, "gemini-3.5-flash-lite")
            self.assertEqual(settings.tts_gemini_model, "gemini-3.8-flash-tts")
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


class LiteModeTest(unittest.TestCase):
    """Lite deployment: no LLM key, podcast disabled - post + blog feed only."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-lite-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        site = self.tmp / "site"
        (site / "src" / "content" / "posts").mkdir(parents=True)
        (site / "public" / "audio").mkdir(parents=True)
        (site / "site.config.json").write_text(json.dumps(SITE_CONFIG_LITE))
        self.old_root = os.environ.pop("PODCAIST_ROOT", None)
        os.environ["PODCAIST_ROOT"] = str(self.tmp)
        os.environ.pop("GEMINI_API_KEY", None)
        self.addCleanup(self._restore_root)

    def _restore_root(self):
        if self.old_root is None:
            os.environ.pop("PODCAIST_ROOT", None)
        else:
            os.environ["PODCAIST_ROOT"] = self.old_root

    def test_lite_generate_skips_podcast_artifacts(self):
        rc = cli.main(["generate", "--dry-run", "--date", "2026-11-30"])
        self.assertEqual(rc, 0)

        posts = list((self.tmp / "site/src/content/posts").glob("2026-11-30-*.md"))
        self.assertEqual(len(posts), 1)
        post = posts[0].read_text()
        self.assertIn("title:", post)
        self.assertNotIn("audio:", post)  # no audio front-matter key in lite

        self.assertFalse((self.tmp / "site/public/audio/2026-11-30.mp3").exists())
        self.assertFalse((self.tmp / "site/public/episodes/2026-11-30.png").exists())
        self.assertFalse((self.tmp / "site/public/podcast.xml").exists())

        blog = self.tmp / "site/public/blog.xml"
        self.assertTrue(blog.exists())
        root = ET.fromstring(blog.read_text())
        self.assertEqual(len(root.findall("channel/item")), 1)

        self.assertTrue((self.tmp / "pipeline/data/trends-2026-11-30.json").exists())
        pack = json.loads((self.tmp / "pipeline/data/pack-2026-11-30.json").read_text())
        self.assertEqual(pack["date"], "2026-11-30")
        self.assertTrue(pack["post_url_slug"])
        self.assertNotIn("social_short", pack)
        self.assertNotIn("social_long", pack)


if __name__ == "__main__":
    unittest.main()
