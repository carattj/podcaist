import shutil
import tempfile
import unittest
from pathlib import Path

from podcaist import cli, demo_audio
from podcaist.config import Settings, Paths

HOSTS = {"a": {"name": "Aria", "voice": "en-US-AriaNeural"}, "b": {"name": "Miles", "voice": "en-US-GuyNeural"}}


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
        hosts=HOSTS,
        paths=Paths(root=tmp, site=tmp, posts=tmp / "posts", audio=tmp / "audio",
                    public=tmp / "public", data=tmp / "data"),
    )


class ParseScriptTest(unittest.TestCase):
    def test_basic_ab_lines(self):
        turns = demo_audio.parse_script("A: Hello there.\nB: Hey! Welcome back.")
        self.assertEqual(turns, [
            {"speaker": "a", "line": "Hello there."},
            {"speaker": "b", "line": "Hey! Welcome back."},
        ])

    def test_case_insensitive_and_host_names(self):
        text = "a: lowercase prefix\nARIA: host name A\nmiles: host name B\nb: last"
        turns = demo_audio.parse_script(text, {"a": "Aria", "b": "Miles"})
        self.assertEqual([t["speaker"] for t in turns], ["a", "a", "b", "b"])

    def test_continuation_lines_append(self):
        text = "A: A longer thought about\nwrapped over two lines.\nB: Nice."
        turns = demo_audio.parse_script(text)
        self.assertEqual(turns[0]["line"], "A longer thought about wrapped over two lines.")
        self.assertEqual(len(turns), 2)

    def test_blank_lines_ignored(self):
        turns = demo_audio.parse_script("A: one\n\n   \nB: two\n")
        self.assertEqual(len(turns), 2)

    def test_json_array_format(self):
        text = '[{"speaker": "a", "line": "Hello"}, {"speaker": "B", "line": "Hi"}]'
        turns = demo_audio.parse_script(text)
        self.assertEqual([t["speaker"] for t in turns], ["a", "b"])
        self.assertEqual(turns[0]["line"], "Hello")

    def test_errors(self):
        for bad in ["", "   \n\n", "nothing prefixed here", "[1, 2, 3]", "[not json",
                    '[{"speaker": "c", "line": "x"}]', '[{"speaker": "a", "line": ""}]']:
            with self.assertRaises(demo_audio.DemoScriptError, msg=repr(bad)):
                demo_audio.parse_script(bad)

    def test_unprefixed_after_first_line_appends(self):
        turns = demo_audio.parse_script("A: start\ncontinuation")
        self.assertEqual(turns[0]["line"], "start continuation")


class CommittedSampleTest(unittest.TestCase):
    def test_sample_script_parses(self):
        sample = Path(__file__).resolve().parents[1] / "demo_script.txt"
        self.assertTrue(sample.exists(), "pipeline/demo_script.txt must be committed")
        turns = demo_audio.parse_script(sample.read_text(encoding="utf-8"), {"a": "Aria", "b": "Miles"})
        self.assertGreaterEqual(len(turns), 8)
        speakers = [t["speaker"] for t in turns]
        self.assertIn("a", speakers)
        self.assertIn("b", speakers)
        for turn in turns:
            self.assertTrue(turn["line"], "no empty lines in sample")


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not available")
class RenderDemoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-demo-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.settings = make_settings(self.tmp)

    def test_stub_render(self):
        script = demo_audio.parse_script("A: Hello and welcome to the demo.\nB: Great to be here, lets test the voices.")
        out = self.tmp / "demo.mp3"
        meta = demo_audio.render_demo(self.settings, script, out, stub=True)
        self.assertTrue(out.exists())
        self.assertGreater(meta["duration"], 1.0)
        self.assertEqual(meta["voice_a"], "en-US-AriaNeural")

    def test_voice_overrides(self):
        script = demo_audio.parse_script("A: One.\nB: Two.")
        out = self.tmp / "demo2.mp3"
        meta = demo_audio.render_demo(
            self.settings,
            script,
            out,
            voice_a="en-US-AvaMultilingualNeural",
            voice_b="en-US-BrianMultilingualNeural",
            stub=True,
        )
        self.assertEqual(meta["voice_a"], "en-US-AvaMultilingualNeural")
        self.assertEqual(meta["voice_b"], "en-US-BrianMultilingualNeural")
        # original settings untouched (frozen dataclass replaced, not mutated)
        self.assertEqual(self.settings.hosts["a"]["voice"], "en-US-AriaNeural")

    def test_cli_stub_end_to_end(self):
        sample = Path(__file__).resolve().parents[1] / "demo_script.txt"
        out = self.tmp / "cli-demo.mp3"
        rc = cli.main([
            "demo-audio",
            "--script", str(sample),
            "--out", str(out),
            "--stub",
        ])
        self.assertEqual(rc, 0)
        self.assertTrue(out.exists())
        self.assertGreater(out.stat().st_size, 1000)

    def test_cli_missing_script_fails(self):
        rc = cli.main(["demo-audio", "--script", str(self.tmp / "nope.txt"), "--stub"])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
