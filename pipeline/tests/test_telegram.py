import shutil
import tempfile
import unittest
from pathlib import Path

from podcaist import cover_art, publish_telegram
from podcaist.config import Settings, Paths

FFMPEG = shutil.which("ffmpeg")


def make_settings(tmp: Path) -> Settings:
    return Settings(
        site_url="https://x.example",
        title="Podcaist",
        tagline="",
        author="T",
        description="d",
        language="en-us",
        podcast_title="Podcaist HF",
        podcast_category="Technology",
        podcast_explicit=False,
        podcast_owner_email="t@e.com",
        hosts={"a": {"name": "Aria", "voice": "v-a"}, "b": {"name": "Miles", "voice": "v-b"}},
        paths=Paths(root=tmp, site=tmp, posts=tmp / "posts", audio=tmp / "audio",
                    public=tmp / "public", data=tmp / "data"),
        telegram_bot_token="123:abc",
        telegram_chat="@podcaist_test",
    )


class BuildCaptionTest(unittest.TestCase):
    def test_basic_composition(self):
        caption = publish_telegram.build_caption(
            "Llama day", "Three models trended today.", "https://x.example/posts/2026-11-30"
        )
        self.assertEqual(
            caption,
            "<b>Llama day</b>\n\nThree models trended today.\n\nhttps://x.example/posts/2026-11-30",
        )

    def test_html_escaping(self):
        caption = publish_telegram.build_caption(
            'A <b> & "quotes" title', "body with <angle> & amp", "https://x.example/a?b=1&c=2"
        )
        self.assertIn("&lt;angle&gt;", caption)
        self.assertIn("&amp;", caption)
        self.assertNotIn("<angle>", caption)
        self.assertIn("b=1&amp;c=2", caption)
        self.assertTrue(caption.startswith("<b>A &lt;b&gt;"))

    def test_truncation_respects_limit(self):
        body = "word " * 500  # 2500 chars
        caption = publish_telegram.build_caption("T" * 90, body, "https://x.example/p", limit=1024)
        # plain length check (excluding the <b></b> tags)
        plain = caption.replace("<b>", "").replace("</b>", "")
        self.assertLessEqual(len(plain), 1024)
        self.assertIn("\u2026", caption)
        self.assertTrue(caption.endswith("https://x.example/p"))

    def test_empty_body(self):
        caption = publish_telegram.build_caption("Title", "", "https://x.example")
        self.assertEqual(caption, "<b>Title</b>\n\nhttps://x.example")


class MultipartTest(unittest.TestCase):
    def test_structure(self):
        body, boundary = publish_telegram.multipart_encode(
            {"chat_id": "@chan", "caption": "hello <b>world</b>"},
            {"audio": ("ep.mp3", b"ID3FAKEDATA", "audio/mpeg")},
        )
        self.assertIn(boundary.encode(), body)
        self.assertTrue(body.startswith(f"--{boundary}".encode()))
        self.assertTrue(body.endswith(f"--{boundary}--\r\n".encode()))
        self.assertIn(b'name="chat_id"', body)
        self.assertIn(b'name="caption"', body)
        self.assertIn(b'filename="ep.mp3"', body)
        self.assertIn(b"Content-Type: audio/mpeg", body)
        self.assertIn(b"ID3FAKEDATA", body)
        self.assertIn(b"hello <b>world</b>", body)


@unittest.skipUnless(FFMPEG, "ffmpeg not available")
class ThumbnailTest(unittest.TestCase):
    def test_png_to_jpeg(self):
        import tempfile

        tmp = Path(tempfile.mkdtemp(prefix="podcaist-tg-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        art = tmp / "art.png"
        cover_art.render_episode_cover("2026-11-30", art)
        settings = make_settings(tmp)
        thumb = publish_telegram.jpeg_thumbnail(settings, art)
        self.assertIsNotNone(thumb)
        self.assertTrue(thumb.startswith(b"\xff\xd8"))  # JPEG magic
        self.assertLessEqual(len(thumb), publish_telegram.THUMBNAIL_MAX_BYTES)

    def test_missing_art_returns_none(self):
        tmp = Path(tempfile.mkdtemp(prefix="podcaist-tg2-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        settings = make_settings(tmp)
        self.assertIsNone(publish_telegram.jpeg_thumbnail(settings, tmp / "nope.png"))


class SendMessageTest(unittest.TestCase):
    def test_requires_secrets(self):
        import tempfile

        from podcaist.config import ConfigError

        tmp = Path(tempfile.mkdtemp(prefix="podcaist-tg-sm-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        settings = make_settings(tmp)
        import dataclasses

        settings = dataclasses.replace(settings, telegram_bot_token=None, telegram_chat=None)
        with self.assertRaises(ConfigError):
            publish_telegram.send_message(settings, "<b>hi</b>")


if __name__ == "__main__":
    unittest.main()
