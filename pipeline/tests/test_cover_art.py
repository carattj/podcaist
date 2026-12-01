import shutil
import struct
import tempfile
import unittest
from pathlib import Path

from podcaist import cover_art


def png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    w, h = struct.unpack(">II", data[16:24])
    return w, h


class FontTest(unittest.TestCase):
    def test_all_glyphs_have_pixels(self):
        for ch, rows in cover_art.FONT.items():
            self.assertTrue(any(rows), f"glyph {ch!r} is empty")
            self.assertEqual(len(rows), 7)

    def test_text_size(self):
        # 10 chars: 10*(5s+4) + 9*(2s)
        w, h = cover_art.text_size("2026-11-30", 14)
        self.assertEqual(w, 10 * (5 * 14 + 4) + 9 * 2 * 14)
        self.assertEqual(h, 7 * 14 + 6)

    def test_unsupported_characters_raise(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(cover_art.CoverArtError):
                cover_art.render_episode_cover("2026-11-30 AB", Path(tmp) / "x.png")


class RenderEpisodeCoverTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-art-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_dimensions_and_validity(self):
        out = cover_art.render_episode_cover("2026-11-30", self.tmp / "ep.png")
        self.assertEqual(png_dimensions(out), (1400, 1400))
        self.assertGreater(out.stat().st_size, 5_000)

    def test_deterministic_bytes(self):
        a = cover_art.render_episode_cover("2026-11-30", self.tmp / "a.png")
        b = cover_art.render_episode_cover("2026-11-30", self.tmp / "b.png")
        self.assertEqual(a.read_bytes(), b.read_bytes())

    def test_different_dates_differ(self):
        a = cover_art.render_episode_cover("2026-11-30", self.tmp / "a.png")
        b = cover_art.render_episode_cover("2026-12-01", self.tmp / "b.png")
        self.assertNotEqual(a.read_bytes(), b.read_bytes())

    def test_text_pixels_present(self):
        scale = 4
        w, h = 340, 60  # wide enough: text is 10*(5s+4) + 9*2s = 312px at s=4
        layer = cover_art._text_layer("2026-11-30", w, h, 10, 5, scale)
        expected = sum(
            sum(bin(row).count("1") for row in cover_art.FONT[ch]) * scale * scale
            for ch in "2026-11-30"
        )
        self.assertEqual(sum(layer), expected)
        self.assertGreater(expected, 0)

    def test_invalid_date_raises(self):
        with self.assertRaises(cover_art.CoverArtError):
            cover_art.render_episode_cover("30-11-2026", self.tmp / "bad.png")
        with self.assertRaises(cover_art.CoverArtError):
            cover_art.render_youtube_banner("2026/11/30", self.tmp / "bad.png")


class RenderYoutubeBannerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-art-yt-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_dimensions_and_deterministic(self):
        a = cover_art.render_youtube_banner("2026-11-30", self.tmp / "yt.png")
        b = cover_art.render_youtube_banner("2026-11-30", self.tmp / "yt2.png")
        self.assertEqual(png_dimensions(a), (1280, 720))
        self.assertEqual(a.read_bytes(), b.read_bytes())


if __name__ == "__main__":
    unittest.main()
