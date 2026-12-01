import shutil
import tempfile
import unittest
from pathlib import Path

from podcaist import synthesize_audio
from podcaist.config import Settings, Paths

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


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
        hosts={"a": {"name": "Aria", "voice": "v-a"}, "b": {"name": "Miles", "voice": "v-b"}},
        paths=Paths(root=tmp, site=tmp, posts=tmp / "posts", audio=tmp / "audio",
                    public=tmp / "public", data=tmp / "data"),
    )


class FormatDurationTest(unittest.TestCase):
    def test_formatting(self):
        self.assertEqual(synthesize_audio.format_duration(0), "0:00")
        self.assertEqual(synthesize_audio.format_duration(59.6), "1:00")
        self.assertEqual(synthesize_audio.format_duration(125.3), "2:05")
        self.assertEqual(synthesize_audio.format_duration(3600), "60:00")


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe not available")
class SynthesizeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-audio-"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.settings = make_settings(self.tmp)

    def test_silence_episode(self):
        script = [
            {"speaker": "a", "line": "Hello there welcome to the show everyone"},
            {"speaker": "b", "line": "Thanks, great to be here again today"},
            {"speaker": "a", "line": "Let us talk about trending models"},
        ]
        out = self.tmp / "ep.mp3"
        meta = synthesize_audio.synthesize_episode(
            self.settings, date_str="2026-11-30", script=script, out_path=out, title="Test", stub=True
        )
        self.assertTrue(out.exists())
        self.assertGreater(meta["duration"], 2.0)
        self.assertGreater(meta["bytes"], 0)
        self.assertEqual(meta["file"], out)

    def test_probe_duration_roundtrip(self):
        chunk = self.tmp / "c.mp3"
        synthesize_audio._silence_chunk(self.settings.ffmpeg_bin, 2.0, chunk)
        duration = synthesize_audio.probe_duration(self.settings.ffprobe_bin, chunk)
        self.assertAlmostEqual(duration, 2.0, delta=0.3)

    def test_concat_metadata(self):
        chunks = []
        for i in range(2):
            c = self.tmp / f"c{i}.mp3"
            synthesize_audio._silence_chunk(self.settings.ffmpeg_bin, 1.0, c)
            chunks.append(c)
        out = self.tmp / "joined.mp3"
        synthesize_audio._concat(self.settings.ffmpeg_bin, chunks, out, title="T", artist="A")
        self.assertTrue(out.exists())
        duration = synthesize_audio.probe_duration(self.settings.ffprobe_bin, out)
        self.assertAlmostEqual(duration, 2.0, delta=0.4)


class MissingBinaryTest(unittest.TestCase):
    """A missing ffmpeg/ffprobe must raise a clear AudioError, not a traceback."""

    def setUp(self):
        import dataclasses
        import tempfile

        self.dataclasses = dataclasses
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-nobin-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.settings = make_settings(self.tmp)

    def test_missing_ffmpeg_clear_error(self):
        settings = self.dataclasses.replace(self.settings, ffmpeg_bin="not-a-real-ffmpeg-xyz")
        with self.assertRaises(synthesize_audio.AudioError) as cm:
            synthesize_audio.synthesize_episode(
                settings,
                date_str="2026-12-02",
                script=[{"speaker": "a", "line": "hello there"}],
                out_path=self.tmp / "x.mp3",
                title="t",
                stub=True,
            )
        self.assertIn("not found", str(cm.exception))
        self.assertIn("FFMPEG_BIN", str(cm.exception))

    def test_missing_ffprobe_clear_error(self):
        with self.assertRaises(synthesize_audio.AudioError) as cm:
            synthesize_audio.probe_duration("not-a-real-ffprobe-xyz", self.tmp / "nope.mp3")
        self.assertIn("not found", str(cm.exception))
        self.assertIn("FFPROBE_BIN", str(cm.exception))


class RetryTest(unittest.TestCase):
    """_synth_line retries transient edge-tts service errors with backoff."""

    def _install_fake_edge_tts(self, failures: int):
        import sys
        import types

        class FakeCommunicate:
            calls = 0

            def __init__(self, text: str, voice: str):
                self.text, self.voice = text, voice

            async def save(self, out: str):
                FakeCommunicate.calls += 1
                if FakeCommunicate.calls <= failures:
                    raise RuntimeError("simulated connection drop")
                Path(out).write_bytes(b"fake-audio")

        fake = types.ModuleType("edge_tts")
        fake.Communicate = FakeCommunicate
        old = sys.modules.pop("edge_tts", None)
        sys.modules["edge_tts"] = fake

        def _restore():
            if old is None:
                sys.modules.pop("edge_tts", None)
            else:
                sys.modules["edge_tts"] = old

        self.addCleanup(_restore)
        return FakeCommunicate

    def setUp(self):
        import asyncio
        import tempfile

        self.asyncio = asyncio
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-retry-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # keep the test fast: backoff -> 10ms
        self._old_backoff = synthesize_audio.SYNTH_BACKOFF_BASE
        synthesize_audio.SYNTH_BACKOFF_BASE = 0.01
        self.addCleanup(setattr, synthesize_audio, "SYNTH_BACKOFF_BASE", self._old_backoff)

    def test_recovers_after_transient_failures(self):
        fake = self._install_fake_edge_tts(failures=2)
        out = self.tmp / "line.mp3"
        self.asyncio.run(synthesize_audio._synth_line("hello there", "v-x", out))
        self.assertTrue(out.exists())
        self.assertEqual(out.read_bytes(), b"fake-audio")
        self.assertEqual(fake.calls, 3)

    def test_raises_clear_error_after_exhausting_retries(self):
        self._install_fake_edge_tts(failures=99)
        out = self.tmp / "line.mp3"
        with self.assertRaises(synthesize_audio.AudioError) as cm:
            self.asyncio.run(synthesize_audio._synth_line("hello there", "v-x", out))
        self.assertIn("3 attempts", str(cm.exception))
        self.assertIn("v-x", str(cm.exception))
        self.assertIn("simulated connection drop", str(cm.exception))
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
