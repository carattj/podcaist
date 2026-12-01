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

SITE_CONFIG_PUB_OFF = {
    **SITE_CONFIG_LITE,
    "publish": {"enabled": False},
}


class EndToEndTest(unittest.TestCase):
    """Offline dry-run: generate -> idempotency -> publish skip -> rss."""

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

    def test_publish_without_secrets_is_all_skip(self):
        for var in ("BLUESKY_IDENTIFIER", "BLUESKY_APP_PASSWORD", "GOOGLE_CLIENT_ID",
                    "GOOGLE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN",
                    "LINKEDIN_ACCESS_TOKEN", "LINKEDIN_AUTHOR_URN",
                    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT"):
            os.environ.pop(var, None)
        self.assertEqual(cli.main(["generate", "--dry-run", "--date", "2026-11-30"]), 0)
        rc = cli.main(["publish", "--date", "2026-11-30"])
        self.assertEqual(rc, 0)  # nothing configured -> all SKIP, not failure

    def test_publish_without_pack_fails(self):
        rc = cli.main(["publish", "--date", "2026-11-30"])
        self.assertEqual(rc, 1)


class ConfigTest(unittest.TestCase):
    def test_load_reads_site_config_and_env(self):
        tmp = Path(tempfile.mkdtemp(prefix="podcaist-cfg-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        site = tmp / "site"
        site.mkdir()
        (site / "site.config.json").write_text(json.dumps(SITE_CONFIG))
        old = {
            k: os.environ.get(k)
            for k in ("PODCAIST_ROOT", "ANTHROPIC_API_KEY", "BLUESKY_IDENTIFIER",
                      "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT")
        }
        os.environ["PODCAIST_ROOT"] = str(tmp)
        os.environ["ANTHROPIC_API_KEY"] = "sk-test"
        os.environ["BLUESKY_IDENTIFIER"] = "me.bsky.social"
        os.environ["TELEGRAM_BOT_TOKEN"] = "123:abc"
        os.environ["TELEGRAM_CHAT"] = "@podcaist"
        try:
            settings = config.load()
            self.assertEqual(settings.site_url, "https://user.github.io/podcaist")
            self.assertEqual(settings.anthropic_key, "sk-test")
            self.assertEqual(settings.bluesky_identifier, "me.bsky.social")
            self.assertEqual(settings.telegram_bot_token, "123:abc")
            self.assertEqual(settings.telegram_chat, "@podcaist")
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
        for var in ("ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT"):
            os.environ.pop(var, None)
        self._saved_telegram = {
            k: os.environ.get(k) for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT")
        }
        self.addCleanup(self._restore_telegram)

    def _restore_telegram(self):
        for key, value in self._saved_telegram.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def tearDown(self):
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
        self.assertTrue((self.tmp / "pipeline/data/pack-2026-11-30.json").exists())

    def test_lite_publish_all_skip_without_secrets(self):
        self.assertEqual(cli.main(["generate", "--dry-run", "--date", "2026-11-30"]), 0)
        rc = cli.main(["publish", "--date", "2026-11-30"])
        self.assertEqual(rc, 0)  # telegram gating no longer requires audio

    def test_lite_publish_telegram_attempts_dm(self):
        self.assertEqual(cli.main(["generate", "--dry-run", "--date", "2026-11-30"]), 0)
        os.environ["TELEGRAM_BOT_TOKEN"] = "123:fake"
        os.environ["TELEGRAM_CHAT"] = "555000111"
        rc = cli.main(["publish", "--date", "2026-11-30"])
        # offline sandbox: the DM is attempted (network error) -> FAIL -> rc 1
        self.assertEqual(rc, 1)


class PublishDisabledTest(unittest.TestCase):
    """publish.enabled=false: post-only mode, no platform is ever attempted."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-puboff-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        site = self.tmp / "site"
        (site / "src" / "content" / "posts").mkdir(parents=True)
        (site / "public" / "audio").mkdir(parents=True)
        (site / "site.config.json").write_text(json.dumps(SITE_CONFIG_PUB_OFF))
        self.old_root = os.environ.pop("PODCAIST_ROOT", None)
        os.environ["PODCAIST_ROOT"] = str(self.tmp)
        self._saved = {k: os.environ.get(k) for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT", "ANTHROPIC_API_KEY")}
        os.environ["TELEGRAM_BOT_TOKEN"] = "123:fake"  # configured but must be ignored
        os.environ["TELEGRAM_CHAT"] = "555000111"
        os.environ.pop("ANTHROPIC_API_KEY", None)
        self.addCleanup(self._restore)

    def _restore(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        if self.old_root is None:
            os.environ.pop("PODCAIST_ROOT", None)
        else:
            os.environ["PODCAIST_ROOT"] = self.old_root

    def test_publish_disabled_needs_no_pack(self):
        # no generate ran - no pack, no post - disabled publish still exits 0
        self.assertEqual(cli.main(["publish", "--date", "2026-11-30"]), 0)

    def test_publish_disabled_ignores_secrets(self):
        # Telegram secrets are set but the flag is off: no attempt is made.
        # (Offline, an attempted send would FAIL and return 1.)
        self.assertEqual(cli.main(["publish", "--date", "2026-11-30"]), 0)

    def test_publish_enabled_still_attempts(self):
        cfg_path = self.tmp / "site" / "site.config.json"
        cfg = json.loads(cfg_path.read_text())
        cfg["publish"] = {"enabled": True}
        cfg_path.write_text(json.dumps(cfg))
        # enabled + no content pack -> error path returns 1 (the flag gate passed)
        self.assertEqual(cli.main(["publish", "--date", "2026-11-30"]), 1)


if __name__ == "__main__":
    unittest.main()
