import base64
import dataclasses
import json
import shutil
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from podcaist import generate_digest, synthesize_audio
from podcaist.config import Settings, Paths

FFMPEG = shutil.which("ffmpeg")


def make_settings(tmp: Path, **overrides) -> Settings:
    defaults = dict(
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
    defaults.update(overrides)
    return Settings(**defaults)


class ProviderResolutionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-prov-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_none_templated(self):
        settings = make_settings(self.tmp)
        self.assertEqual(generate_digest.resolve_provider(settings), "templated")

    def test_gemini_wins_over_claude(self):
        settings = make_settings(self.tmp, gemini_key="g", anthropic_key="c")
        self.assertEqual(generate_digest.resolve_provider(settings), "gemini")

    def test_claude_alone(self):
        settings = make_settings(self.tmp, anthropic_key="c")
        self.assertEqual(generate_digest.resolve_provider(settings), "claude")

    def test_generate_pack_uses_gemini_caller_when_key_set(self):
        settings = make_settings(self.tmp, gemini_key="g")
        trends = {
            "models": [{"id": "m/m", "likes": 1, "downloads": 2, "pipeline_tag": None, "url": "u"}],
            "datasets": [], "spaces": [],
            "papers": [{"id": "1", "title": "P", "upvotes": 1, "authors": [], "url": "u", "summary": ""}],
        }

        captured = {}

        def fake_caller(payload):
            captured["payload"] = payload
            return json.dumps({
                "title": "Gemini wrote this",
                "description": "A pack.",
                "post_body": "## Body",
                "script": [{"speaker": "a", "line": "x"}] * 10,
            })

        pack = generate_digest.generate_pack(settings, trends, llm_call=fake_caller)
        self.assertEqual(pack["title"], "Gemini wrote this")
        self.assertIn("TRENDING MODELS", captured["payload"])


class GeminiExtractionTest(unittest.TestCase):
    def _response(self, texts):
        return {
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "text", "text": t} for t in texts],
                },
                {"type": "tool_call"},
            ]
        }

    def test_extracts_text_blocks(self):
        data = self._response(["part one ", '{"title": "hi"}'])
        self.assertEqual(generate_digest._extract_gemini_text(data), 'part one \n{"title": "hi"}')

    def test_empty_raises_on_call_level(self):
        data = {"steps": [{"type": "tool_call"}]}
        self.assertEqual(generate_digest._extract_gemini_text(data), "")

    def test_call_gemini_sends_expected_body(self):
        tmp = Path(tempfile.mkdtemp(prefix="podcaist-gemini-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        settings = make_settings(tmp, gemini_key="test-key", gemini_model="gemini-4-hydrogen")

        from podcaist import http as http_mod

        captured = {}

        def fake_json_request(url, *, method="GET", headers=None, payload=None, timeout=60, retries=3):
            captured["url"] = url
            captured["method"] = method
            captured["headers"] = headers
            captured["payload"] = payload
            return self._response(['{"title": "hi"}'])

        with mock.patch.object(http_mod, "json_request", fake_json_request):
            text = generate_digest.call_gemini(settings, "trend data here")

        self.assertEqual(text, '{"title": "hi"}')
        self.assertTrue(captured["url"].endswith("/v1beta/interactions"))
        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["headers"]["x-goog-api-key"], "test-key")
        self.assertEqual(captured["payload"]["model"], "gemini-4-hydrogen")
        self.assertIn("trend data here", captured["payload"]["input"])

    def test_call_gemini_requires_key(self):
        tmp = Path(tempfile.mkdtemp(prefix="podcaist-gemini2-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        settings = make_settings(tmp)
        with self.assertRaises(generate_digest.DigestError):
            generate_digest.call_gemini(settings, "x")


class GeminiTtsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="podcaist-gtts-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_prompt_format(self):
        settings = make_settings(self.tmp)
        script = [
            {"speaker": "a", "line": "Hello"},
            {"speaker": "b", "line": "Hi there"},
        ]
        prompt = synthesize_audio._gemini_tts_prompt(settings, script)
        self.assertIn("Aria: Hello", prompt)
        self.assertIn("Miles: Hi there", prompt)
        self.assertIn("TTS the following conversation", prompt)

    def test_request_body_shape(self):
        settings = make_settings(
            self.tmp,
            gemini_key="k",
            tts_gemini_model="gemini-3.1-flash-tts-preview",
            tts_gemini_voice_a="Kore",
            tts_gemini_voice_b="Puck",
        )
        captured = {}

        # direct body-shape check via monkeypatched http
        from podcaist import http as http_mod

        def fake_json_request(url, *, method="GET", headers=None, payload=None, timeout=60, retries=3):
            captured["url"] = url
            captured["payload"] = payload
            return {
                "candidates": [
                    {"content": {"parts": [{"inlineData": {
                        "mimeType": "audio/L16;codec=pcm;rate=16000",
                        "data": base64.b64encode(b"\x01\x02").decode(),
                    }}]}}
                ]
            }

        with mock.patch.object(http_mod, "json_request", fake_json_request):
            pcm, rate = synthesize_audio._gemini_speech_request(settings, "the prompt")

        self.assertEqual(pcm, b"\x01\x02")
        self.assertEqual(rate, 16000)
        self.assertTrue(captured["url"].endswith("/models/gemini-3.1-flash-tts-preview:generateContent"))
        body = captured["payload"]
        gen = body["generationConfig"]
        self.assertEqual(gen["responseModalities"], ["AUDIO"])
        speakers = gen["speechConfig"]["multiSpeakerVoiceConfig"]["speakerVoiceConfigs"]
        self.assertEqual([s["speaker"] for s in speakers], ["Aria", "Miles"])
        self.assertEqual(
            [s["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] for s in speakers],
            ["Kore", "Puck"],
        )

    def test_missing_key_fails_loudly(self):
        settings = make_settings(self.tmp, tts_engine="gemini")
        with self.assertRaises(synthesize_audio.AudioError) as cm:
            synthesize_audio.synthesize_episode(
                settings,
                date_str="2026-12-04",
                script=[{"speaker": "a", "line": "x"}],
                out_path=self.tmp / "o.mp3",
                title="t",
            )
        self.assertIn("GEMINI_API_KEY", str(cm.exception))

    def test_no_audio_in_response_raises(self):
        settings = make_settings(self.tmp, gemini_key="k")
        from podcaist import http as http_mod

        with mock.patch.object(http_mod, "json_request", lambda *a, **k: {"candidates": []}):
            with self.assertRaises(synthesize_audio.AudioError):
                synthesize_audio._gemini_speech_request(settings, "p")

    @unittest.skipUnless(FFMPEG, "ffmpeg not available")
    def test_pcm_to_mp3_encoding(self):
        settings = make_settings(self.tmp)
        # 2 seconds of 16-bit mono silence at 24kHz = 48000 samples x 2 bytes
        pcm = b"\x00\x00" * 48000
        out = self.tmp / "encoded.mp3"
        synthesize_audio._encode_pcm(settings, pcm, 24000, out, "Test Title")
        self.assertTrue(out.exists())
        duration = synthesize_audio.probe_duration(settings.ffprobe_bin, out)
        self.assertAlmostEqual(duration, 2.0, delta=0.3)


if __name__ == "__main__":
    unittest.main()
