#!/usr/bin/env python3
"""Live validation of the exact Gemini API calls podcaist makes.

Run this from any machine with internet access (NOT the restricted sandbox):

    export GEMINI_API_KEY="your-key"
    python3 scripts/test_gemini_live.py

Tests, in order:
  1. basic         - Interactions API call with gemini-3.5-flash-lite
                      (key, endpoint, response parsing)
  2. investigation - the 2-step pipeline flow: fetch live HF trends (top 3
                      models, 3 datasets, 3 Spaces, 3 papers), fetch their
                      README pages, and write the content pack from the
                      source material with gemini-3.8-flash; on 503/429
                      overload it falls back to gemini-3.5-flash-lite
  3. tts           - generateContent multi-speaker speech (gemini-3.8-flash-tts,
                      Kore/Puck): ONE content whose parts carry one
                      speech_metadata.speaker tag per dialogue line,
                      voicing the script from test 2 -> playable mp3

Outputs land in pipeline/tmp/gemini-live-test/ (gitignored):
  pack.json, episode-test.mp3, error-*.json (paste these back on failure).

Requires ffmpeg for the mp3 step (otherwise the raw PCM is kept with
conversion instructions). Stdlib only - no repo imports, no venv needed.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
HF_API = "https://huggingface.co/api"
OUT_DIR = Path(__file__).resolve().parents[1] / "pipeline" / "tmp" / "gemini-live-test"

DEFAULT_BASIC_MODEL = "gemini-3.5-flash-lite"
DEFAULT_DIGEST_MODEL = "gemini-3.8-flash"
DEFAULT_FALLBACK_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_VOICE_A = "Kore"
DEFAULT_VOICE_B = "Puck"

RETRY_BACKOFF_SECONDS = (3, 10, 30)

CARD_CHAR_BUDGET = 4000

EMBEDDED_TRENDS = {
    "models": [
        {"id": "meta-llama/Llama-4-13B-Instruct", "likes": 4321, "downloads": 1250000,
         "pipeline_tag": "text-generation",
         "url": "https://huggingface.co/meta-llama/Llama-4-13B-Instruct"},
        {"id": "Qwen/Qwen3-VL-72B", "likes": 2210, "downloads": 880000,
         "pipeline_tag": "image-text-to-text",
         "url": "https://huggingface.co/Qwen/Qwen3-VL-72B"},
        {"id": "black-forest-labs/FLUX.2-dev", "likes": 1900, "downloads": 40213,
         "pipeline_tag": "text-to-image",
         "url": "https://huggingface.co/black-forest-labs/FLUX.2-dev"},
    ],
    "datasets": [
        {"id": "openai/gsm-pro", "likes": 310,
         "url": "https://huggingface.co/datasets/openai/gsm-pro"},
        {"id": "HuggingFaceTB/smoltalk2", "likes": 205,
         "url": "https://huggingface.co/datasets/HuggingFaceTB/smoltalk2"},
        {"id": "argilla/hf-reasoning-v1", "likes": 132,
         "url": "https://huggingface.co/datasets/argilla/hf-reasoning-v1"},
    ],
    "spaces": [
        {"id": "ai-town-neo/agent-arcade", "likes": 512,
         "url": "https://huggingface.co/spaces/ai-town-neo/agent-arcade"},
        {"id": "videogen-lab/instant-cut", "likes": 288,
         "url": "https://huggingface.co/spaces/videogen-lab/instant-cut"},
        {"id": "openvla/openvla-3-playground", "likes": 190,
         "url": "https://huggingface.co/spaces/openvla/openvla-3-playground"},
    ],
    "papers": [
        {"title": "Mixture-of-Recursors: Looping Beats Stacking", "upvotes": 42,
         "url": "https://huggingface.co/papers/2611.01234",
         "summary": "We revisit depth via recurrence and show that a small looping model matches deeper stacks at a fraction of the compute. Scaling loops instead of layers preserves quality while cutting memory, suggesting recurrent depth as a practical path for efficient long-context reasoning."},
        {"title": "Quart: Post-Training Quantization Below 2 Bits", "upvotes": 17,
         "url": "https://huggingface.co/papers/2611.05678",
         "summary": "A post-training quantization method that keeps 99% of FP16 accuracy at 1.8 bits per weight by jointly optimizing codebook assignment and calibration order."},
        {"title": "AgentBench-X: Evaluating Tool Use Under Latency Constraints", "upvotes": 9,
         "url": "https://huggingface.co/papers/2611.07001",
         "summary": "A benchmark measuring agent frameworks under real-time budgets, finding that most planners trade correctness for latency far earlier than necessary."},
    ],
}

EMBEDDED_CARDS = {
    "meta-llama/Llama-4-13B-Instruct": (
        "# Llama 4 13B Instruct\n\nLlama 4 is a multilingual, multimodal "
        "instruction-tuned model with an early-fusion vision encoder. It "
        "supports a 128k context window and is optimized for chat and "
        "tool use. Weights released under the Llama Community License.\n\n"
        "## Benchmarks\nStrong gains on MMMU and HumanEval versus Llama 3."
    ),
    "openai/gsm-pro": (
        "# GSM-Pro\n\nA gradient-of-difficulty extension of grade-school "
        "math: every problem ships with verified step labels so training "
        "runs can weight reasoning depth instead of final answers alone."
    ),
    "ai-town-neo/agent-arcade": (
        "# Agent Arcade\n\nA Gradio Space where browser-game agents compete "
        "under token budgets. Ships with replay UI, leaderboard and an "
        "evaluation harness for tool-using models."
    ),
}


def request_json(url: str, payload: dict, api_key: str, timeout: int) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_text(url: str, timeout: int = 30) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "podcaist-live-test/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def call_with_retries(label: str, url: str, payload: dict, api_key: str, timeout: int, attempts: int = 4):
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            return request_json(url, payload, api_key, timeout)
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            save_error(f"error-{label}-attempt{attempt}.json", {"status": e.code, "body": raw})
            last_error = RuntimeError(f"HTTP {e.code}: {raw[:800]}")
        except Exception as e:
            save_error(f"error-{label}-attempt{attempt}.json", {"error": f"{type(e).__name__}: {e}"})
            last_error = e
        if attempt < attempts:
            wait = RETRY_BACKOFF_SECONDS[min(attempt - 1, len(RETRY_BACKOFF_SECONDS) - 1)]
            print(f"  attempt {attempt} failed ({last_error}); retrying in {wait}s...")
            time.sleep(wait)
    raise last_error


def save_error(name: str, data) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / name).write_text(
        json.dumps(data, indent=2, ensure_ascii=False)[:20000], encoding="utf-8"
    )


def fetch_trends() -> tuple[dict, str]:
    def _get(url: str):
        with urllib.request.urlopen(urllib.request.Request(url), timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    try:
        models_raw = _get(f"{HF_API}/models?sort=trendingScore&direction=-1&limit=3")
        datasets_raw = _get(f"{HF_API}/datasets?sort=trendingScore&direction=-1&limit=3")
        spaces_raw = _get(f"{HF_API}/spaces?sort=trendingScore&direction=-1&limit=3")
        papers_raw = _get(f"{HF_API}/daily_papers") or []
    except Exception as e:
        print(f"  HF fetch failed ({type(e).__name__}: {e}); using embedded sample data")
        return EMBEDDED_TRENDS, "embedded sample"

    def _model(m):
        return {
            "id": m.get("id", ""),
            "likes": m.get("likes", 0),
            "downloads": m.get("downloads") or m.get("downloadsAllTime") or 0,
            "pipeline_tag": m.get("pipeline_tag"),
            "url": f"https://huggingface.co/{m.get('id', '')}",
        }

    def _simple(kind, it):
        return {
            "id": it.get("id", ""),
            "likes": it.get("likes", 0),
            "url": f"https://huggingface.co/{kind}/{it.get('id', '')}",
        }

    papers = []
    for p in papers_raw[:3]:
        paper = p.get("paper") or {}
        papers.append({
            "title": paper.get("title", ""),
            "upvotes": p.get("upvotes") or paper.get("upvotes") or 0,
            "url": f"https://huggingface.co/papers/{paper.get('id', '')}",
            "summary": (paper.get("summary") or "")[:1500],
        })
    return {
        "models": [_model(m) for m in models_raw],
        "datasets": [_simple("datasets", d) for d in datasets_raw],
        "spaces": [_simple("spaces", s) for s in spaces_raw],
        "papers": papers,
    }, "live HF data"


def clean_card(raw: str) -> str:
    """Truncate a README and strip badge/image noise lines."""
    kept = []
    for line in raw.splitlines():
        stripped = line.strip()
        if (
            stripped.startswith("[!")
            or "<img" in stripped
            or "img.shields.io" in stripped
            or "huggingface.co/badge" in stripped
        ):
            continue
        kept.append(line)
    text = "\n".join(kept).strip()
    return text[:CARD_CHAR_BUDGET]


def fetch_cards(trends: dict) -> dict[str, str]:
    """Fetch the README pages of the top items (the 'search' step)."""
    cards: dict[str, str] = {}
    skipped: list[str] = []
    targets = []
    for m in trends.get("models", []):
        targets.append((m["id"], f"https://huggingface.co/{m['id']}/raw/main/README.md"))
    for d in trends.get("datasets", []):
        targets.append((d["id"], f"https://huggingface.co/datasets/{d['id']}/raw/main/README.md"))
    for s in trends.get("spaces", []):
        targets.append((s["id"], f"https://huggingface.co/spaces/{s['id']}/raw/main/README.md"))
    for repo_id, url in targets:
        try:
            raw = get_text(url)
        except Exception:
            skipped.append(repo_id)
            continue
        card = clean_card(raw)
        if card:
            cards[repo_id] = card
        else:
            skipped.append(repo_id)
    print(f"  source pages: {len(cards)} fetched, {len(skipped)} skipped" + (f" ({', '.join(skipped)})" if skipped else ""))
    return cards


def build_prompt(trends: dict, cards: dict) -> str:
    lines = ["TRENDING MODELS (rank order):"]
    for i, m in enumerate(trends.get("models", []), 1):
        lines.append(
            f"{i}. {m['id']} | likes={m['likes']} downloads={m['downloads']}"
            f" | task={m.get('pipeline_tag') or 'unknown'} | {m['url']}"
        )
    if trends.get("datasets"):
        lines.append("TRENDING DATASETS:")
        for i, d in enumerate(trends["datasets"], 1):
            lines.append(f"{i}. {d['id']} | likes={d['likes']} | {d['url']}")
    if trends.get("spaces"):
        lines.append("TRENDING SPACES:")
        for i, s in enumerate(trends["spaces"], 1):
            lines.append(f"{i}. {s['id']} | likes={s['likes']} | {s['url']}")
    if trends.get("papers"):
        lines.append("TOP DAILY PAPERS:")
        for i, p in enumerate(trends["papers"], 1):
            lines.append(f"{i}. \"{p['title']}\" | upvotes={p['upvotes']} | {p['url']}")
    data_block = "\n".join(lines)

    source_lines = []
    for repo_id, card in cards.items():
        source_lines.append(f"--- PAGE: {repo_id} ---\n{card}\n")
    for p in trends.get("papers", []):
        if p.get("summary"):
            source_lines.append(f"--- PAPER: {p['title']} ---\n{p['summary']}\n")
    source_block = "\n".join(source_lines)

    return f"""\
You are the writer of "Podcaist - Hugging Face Daily Trends", a short daily \
podcast and blog digest about what is trending on Hugging Face. Two hosts, \
Kore and Puck, discuss the day's trends in a warm, nerdy, fast-moving style.

You receive one block of trend data and one block of fetched source pages \
(the READMEs / model cards / abstracts of the top items). Write the content \
pack.

STRICT RULES:
- Investigate the top items using the SOURCE MATERIAL: what each one actually \
is, who is behind it, what changed, what the authors claim.
- Every claim must come from the trend data or the source pages. Never invent \
facts. If the material is thin, say so honestly instead of guessing.
- No URLs or markdown in script lines (they get read aloud). No emojis. No \
sound effects, no stage directions.

INVESTIGATION:
- For each of the top 3 models and the leading paper, dig into the source \
page and bring commentary and insight: why it matters, honest caveats, light \
opinion grounded in the material.
- Do not recite the data block - the conversation must add what the rundown \
cannot. Open with the common understanding (or misconception) of a story, \
bring in what the source page revealed, discuss implications.
- Datasets and Spaces can get a quick-fire treatment.

DIALOGUE STYLE (applies to "script"): conversational back-and-forth; \
alternate short punchy statements with longer explanations; affirmations \
("Right," "Exactly"); informal, enthusiastic tone; rhetorical questions to \
transition; analogies for complex ideas; one host poses questions, the other \
explains; address the audience at times; open with "Hey everyone, welcome \
back." and frame the day as a deep dive; close with "So as we wrap things \
up...", "And on that note...", "Until next time, keep [relevant verb]."

Return ONLY a JSON object (no markdown fences, no commentary) with keys:
- "title": string, max 90 chars, engaging but factual
- "description": string, max 220 chars
- "post_body": markdown blog post, 300-400 words, practitioner tone, \
reference only the provided trend data (source-page context belongs in the \
conversation, not the post)
- "script": array of 8-14 objects {{"speaker": "a"|"b", "line": string}} - a \
conversation between Kore ("a") and Puck ("b") following the DIALOGUE STYLE, \
investigating the top stories from the source material. Each line is 1-4 \
sentences.

DATA:
{data_block}

SOURCE MATERIAL (fetched pages of the top items):
{source_block}"""


def extract_json(text: str) -> dict:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1).strip()
    start = cleaned.find("{")
    if start == -1:
        raise ValueError("no JSON object in response")
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if escape:
            escape = False
            continue
        if ch == "\\":
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(cleaned[start : i + 1])
    raise ValueError("unbalanced JSON in response")


def extract_text(data: dict) -> str:
    texts = []
    for step in data.get("steps", []) or []:
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []) or []:
            if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                texts.append(block["text"])
    return "\n".join(texts)


def encode_pcm_to_mp3(pcm: bytes, rate: int, out_path: Path) -> bool:
    pcm_path = out_path.with_suffix(".pcm")
    pcm_path.write_bytes(pcm)
    cmd = [
        "ffmpeg", "-y", "-f", "s16le", "-ar", str(rate), "-ac", "1",
        "-i", str(pcm_path), "-ar", "44100", "-ac", "1",
        "-c:a", "libmp3lame", "-b:a", "64k", str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(f"  ffmpeg failed: {proc.stderr[-300:]}")
        print(f"  raw PCM kept at {pcm_path} (convert with: ffmpeg -f s16le -ar {rate} -ac 1 -i {pcm_path.name} out.mp3)")
        return False
    pcm_path.unlink(missing_ok=True)
    return True


def test_basic(api_key: str, model: str) -> bool:
    print(f"\n[1/3] basic Interactions call (model: {model})")
    t0 = time.time()
    try:
        data = call_with_retries(
            "basic", f"{GEMINI_BASE}/interactions",
            {"model": model, "input": "Reply with exactly: podcaist key check OK"},
            api_key, timeout=60,
        )
    except Exception as e:
        print(f"  FAIL: {e}")
        return False
    text = extract_text(data)
    ok = bool(text.strip())
    print(f"  {'OK' if ok else 'FAIL (empty text)'} in {time.time() - t0:.1f}s | response: {text.strip()[:80]!r}")
    return ok


def test_investigation(api_key: str, model: str, sample: bool, fallback_model: str, no_fallback: bool) -> dict | None:
    print(f"\n[2/3] 2-step investigation (model: {model}, no grounding tools)")
    if sample:
        trends, source = EMBEDDED_TRENDS, "embedded sample (--sample)"
    else:
        trends, source = fetch_trends()
    print(f"  trend source: {source}")
    if sample:
        cards = dict(EMBEDDED_CARDS)
        print(f"  source pages: {len(cards)} embedded sample cards")
    else:
        cards = fetch_cards(trends)
    prompt = build_prompt(trends, cards)
    print(f"  prompt size: {len(prompt) / 1000:.1f} KB")

    candidates = [model]
    if not no_fallback:
        candidates.append(fallback_model)
    data = None
    used_model = model
    for i, candidate in enumerate(candidates):
        try:
            t0 = time.time()
            data = call_with_retries(
                "investigation", f"{GEMINI_BASE}/interactions",
                {"model": candidate, "input": prompt},
                api_key, timeout=240,
            )
            used_model = candidate
            break
        except Exception as e:
            transient = "HTTP 503" in str(e) or "HTTP 429" in str(e)
            if transient and i < len(candidates) - 1:
                print(f"  {candidate} is overloaded (503/429); falling back to {candidates[i + 1]}")
                continue
            print(f"  FAIL: {e}")
            return None
    if used_model != model:
        print(f"  note: pack generated with fallback model {used_model}")

    text = extract_text(data)
    if not text.strip():
        save_error("error-investigation-empty.json", data)
        print("  FAIL: no text in response (saved error-investigation-empty.json)")
        return None
    try:
        pack = extract_json(text)
    except Exception as e:
        save_error("error-investigation-unparsable.json", {"text": text[:5000]})
        print(f"  FAIL: JSON extraction ({e}); raw text saved")
        return None
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "pack.json").write_text(json.dumps(pack, indent=2, ensure_ascii=False), encoding="utf-8")
    script = pack.get("script", [])
    print(f"  OK in {time.time() - t0:.1f}s | model: {used_model} | title: {pack.get('title', '?')!r}")
    print(f"  script: {len(script)} turns | full pack saved to {OUT_DIR / 'pack.json'}")
    for turn in script[:4]:
        speaker = "Kore" if turn.get("speaker") == "a" else "Puck"
        print(f"    {speaker}: {turn.get('line', '')[:90]}")
    return pack


def test_tts(api_key: str, pack: dict | None, tts_model: str, voice_a: str, voice_b: str, full: bool) -> bool:
    print(f"\n[3/3] Gemini multi-speaker TTS (model: {tts_model}, voices: {voice_a}/{voice_b})")
    script = (pack or {}).get("script") or [
        {"speaker": "a", "line": "Hey everyone, welcome back to the fallback script."},
        {"speaker": "b", "line": "This is a minimal conversation to test the speech synthesis."},
        {"speaker": "a", "line": "Right, exactly. If you hear this, the TTS call works."},
        {"speaker": "b", "line": "And on that note, until next time, keep testing."},
    ]
    if not full:
        script = script[:8]
    parts = []
    for turn in script:
        speaker = "Kore" if turn.get("speaker") == "a" else "Puck"
        parts.append({"text": turn.get("line", ""), "speech_metadata": {"speaker": speaker}})
    body = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "multiSpeakerVoiceConfig": {
                    "speakerVoiceConfigs": [
                        {"speaker": "Kore", "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_a}}},
                        {"speaker": "Puck", "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_b}}},
                    ]
                }
            },
        },
    }
    t0 = time.time()
    try:
        data = call_with_retries(
            "tts", f"{GEMINI_BASE}/models/{tts_model}:generateContent", body, api_key, timeout=420
        )
    except Exception as e:
        print(f"  FAIL: {e}")
        return False
    inline = None
    for candidate in data.get("candidates") or []:
        for part in (candidate.get("content") or {}).get("parts") or []:
            if isinstance(part, dict) and part.get("inlineData"):
                inline = part["inlineData"]
    if not inline or not inline.get("data"):
        save_error("error-tts-noaudio.json", data)
        print("  FAIL: no inlineData audio in response (saved error-tts-noaudio.json)")
        return False
    mime = inline.get("mimeType", "audio/L16;codec=pcm;rate=24000")
    rate_match = re.search(r"rate=(\d+)", mime)
    rate = int(rate_match.group(1)) if rate_match else 24000
    pcm = base64.b64decode(inline["data"])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "episode-test.mp3"
    encoded = encode_pcm_to_mp3(pcm, rate, out_path)
    if not encoded:
        return False
    print(f"  OK in {time.time() - t0:.1f}s | {len(script)} turns, {len(pcm) / 1e6:.1f} MB PCM @ {rate} Hz")
    print(f"  listen to: {out_path}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--digest-model", default=DEFAULT_DIGEST_MODEL, help=f"model for the investigation test (default: {DEFAULT_DIGEST_MODEL})")
    parser.add_argument("--fallback-model", default=DEFAULT_FALLBACK_MODEL, help=f"digest fallback on 503/429 overload (default: {DEFAULT_FALLBACK_MODEL})")
    parser.add_argument("--no-fallback", action="store_true", help="disable the digest fallback model")
    parser.add_argument("--tts-model", default=DEFAULT_TTS_MODEL, help=f"model for the TTS test (default: {DEFAULT_TTS_MODEL})")
    parser.add_argument("--voice-a", default=DEFAULT_VOICE_A, help=f"host A voice (default: {DEFAULT_VOICE_A})")
    parser.add_argument("--voice-b", default=DEFAULT_VOICE_B, help=f"host B voice (default: {DEFAULT_VOICE_B})")
    parser.add_argument("--sample", action="store_true", help="skip live HF fetches, use embedded sample trends and cards")
    parser.add_argument("--full-script", action="store_true", help="TTS the entire generated script (slower)")
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        print("GEMINI_API_KEY is not set - export it first (aistudio.google.com/apikey)")
        return 2

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results = {}
    results["basic"] = test_basic(api_key, DEFAULT_BASIC_MODEL)
    pack = test_investigation(api_key, args.digest_model, args.sample, args.fallback_model, args.no_fallback)
    results["investigation"] = pack is not None
    results["tts"] = test_tts(api_key, pack, args.tts_model, args.voice_a, args.voice_b, args.full_script)

    print("\n=== SUMMARY ===")
    for name, ok in results.items():
        print(f"  {name:14s} {'OK' if ok else 'FAIL'}")
    failures = [n for n, ok in results.items() if not ok]
    if failures:
        print(f"\n{len(failures)} test(s) failed - error files in {OUT_DIR}/ (paste them back for a shape fix)")
    else:
        print("\nall green - the planned pipeline changes are safe to implement")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
