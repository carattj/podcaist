"""Generate the daily digest with Gemini: blog body and dialogue script.

The LLM returns strict JSON; Python composes the final markdown post with a
deterministic front matter (never trust the LLM with YAML).  A deterministic
templated implementation is used for dry-runs, keyless operation, and as a
fallback when the Gemini call fails.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from . import http
from .config import Settings

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


class DigestError(RuntimeError):
    pass


def build_input(trends: dict[str, Any], cards: dict[str, str] | None = None) -> str:
    """Compact the trend archive and fetched source pages into the payload."""
    lines: list[str] = []

    lines.append("TRENDING MODELS (rank order):")
    for i, m in enumerate(trends.get("models", []), 1):
        lines.append(
            f"{i}. {m['id']} | likes={m['likes']} downloads={m['downloads']}"
            f" | task={m.get('pipeline_tag') or 'unknown'} | url={m['url']}"
        )

    lines.append("TRENDING DATASETS:")
    for i, d in enumerate(trends.get("datasets", []), 1):
        lines.append(f"{i}. {d['id']} | likes={d['likes']} | url={d['url']}")

    lines.append("TRENDING SPACES:")
    for i, s in enumerate(trends.get("spaces", []), 1):
        lines.append(f"{i}. {s['id']} | likes={s['likes']} | url={s['url']}")

    lines.append("TOP DAILY PAPERS:")
    for i, p in enumerate(trends.get("papers", []), 1):
        authors = ", ".join(p.get("authors", [])[:3])
        lines.append(
            f"{i}. \"{p['title']}\" | upvotes={p['upvotes']}"
            f" | authors={authors} | url={p['url']}"
        )

    source: list[str] = []
    for repo_id, card in (cards or {}).items():
        source.append(f"--- PAGE: {repo_id} ---\n{card}\n")
    for p in trends.get("papers", [])[:3]:
        if p.get("summary"):
            source.append(f"--- PAPER: {p['title']} ---\n{p['summary']}\n")
    if source:
        lines.append("")
        lines.append("SOURCE MATERIAL (fetched pages of the top items):")
        lines.extend(source)

    return "\n".join(lines)


SYSTEM_PROMPT_TEMPLATE = """\
You are the writer of "{podcast_title}", a short daily podcast and blog digest \
about what is trending on Hugging Face. Two hosts, {host_a} and {host_b}, \
discuss the day's trends in a warm, nerdy, fast-moving style.

You receive one block of trend data and one block of fetched source pages \
(the READMEs / model cards / abstracts of the top items). Write the day's \
content pack.

STRICT RULES:
- Investigate the top items using the SOURCE MATERIAL: what each one actually \
is, who is behind it, what changed, what the authors claim.
- Every claim must come from the trend data or the source pages. Never invent \
facts. If the material is thin, say so honestly instead of guessing.
- Use exact repo IDs and mark up links in markdown. No emojis. No clickbait. \
Confident but honest about uncertainty.

INVESTIGATION:
- For each of the top 3 models and the leading paper, dig into the source \
page and bring commentary and insight: why it matters, honest caveats, light \
opinion grounded in the material.
- Do not recite the data block - the conversation must add what the rundown \
cannot. Open with the common understanding (or misconception) of a story, \
bring in what the source page revealed, discuss implications.
- Datasets and Spaces can get a quick-fire treatment.

DIALOGUE STYLE (applies to the "script" key):
1. Opening: begin with "Hey everyone, welcome back." and introduce the topic as a deep dive.
2. Dialog structure: conversational back-and-forth; alternate short, punchy statements with longer explanations; frequent affirmations like "Right," "Exactly," "Absolutely."
3. Language and tone: informal and accessible; contractions and colloquialisms; enthusiastic, energetic; rhetorical questions to transition ("It's fascinating, isn't it?"); casual phrases like "You know" and "I mean."
4. Content presentation: introduce source material (papers, models) early; explain complex ideas with analogies ("It's like..."); break ideas into digestible chunks with numbered points or clear transitions.
5. Interaction between hosts: one host poses questions or expresses confusion, the other explains; validate each other ("You've hit the nail on the head"); build on each other's ideas for a collaborative feel.
6. Engagement: address the audience directly at times ("So to everyone listening..."); pose thought-provoking questions for them to consider.
7. Structure and pacing: start with a broad introduction and narrow to specifics; use "So we've established..." to summarize and move to new points; brisk pace with moments of reflection on bigger ideas.
8. Concluding: signal the wrap-up with "So as we wrap things up..."; pose a final thought-provoking takeaway; transition with "And on that note..."; encourage engagement ("stay curious, keep those questions coming"); sign off consistently with "Until next time, keep [relevant verb]."
9. Overall flow: begin with the common understanding (or misconception) of a story, bring in the data that challenges or deepens it, discuss implications and broader context, and close with how it affects the listener or the field at large.

Balance informative content with engaging conversation - always friendly and \
accessible, whatever the complexity.

Return ONLY a JSON object (no markdown fences, no commentary) with keys:
- "title": string, max 90 chars, engaging but factual (e.g. "Llama-4 dominates, \
and a 1.8-bit quant shocker")
- "description": string, one or two sentences, max 220 chars
- "post_body": markdown blog post (NO YAML front matter, start with a "##" \
heading). 300-500 words. Sections: a short intro; "## Trending models" with a \
bolded repo id + markdown link + 1-3 sentences each on why it matters; \
"## Datasets & Spaces" briefly; "## Papers worth reading" with title links and \
one line each; a short outro inviting listeners back tomorrow. Write for \
practitioners, not marketers. This is the written companion, not a transcript.
- "script": array of 16-28 objects {{"speaker": "a"|"b", "line": string}}. A \
conversation between {host_a} ("a") and {host_b} ("b") following the DIALOGUE \
STYLE guide above: welcoming deep-dive opening; the top 3-4 items investigated \
from the source material with specifics, a paper if interesting, a quick fire \
round for the rest; the wrap-up sequence to close. 4-7 minutes when read aloud \
(~600-950 words total). Each line is 1-4 sentences. No URLs or markdown in \
script lines (they get read aloud). No sound effects, no stage directions.
"""


def build_system_prompt(settings: Settings) -> str:
    return SYSTEM_PROMPT_TEMPLATE.format(
        podcast_title=settings.podcast_title,
        host_a=settings.host_a,
        host_b=settings.host_b,
    )


def extract_json(text: str) -> dict[str, Any]:
    """Extract the first balanced JSON object from an LLM response."""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1).strip()
    start = cleaned.find("{")
    if start == -1:
        raise DigestError("no JSON object found in LLM response")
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
                try:
                    return json.loads(cleaned[start : i + 1])
                except json.JSONDecodeError as e:
                    raise DigestError(f"malformed JSON from LLM: {e}") from None
    raise DigestError("unbalanced JSON object in LLM response")


def validate_pack(pack: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize the content pack returned by the model."""
    required = ("title", "description", "post_body", "script")
    missing = [k for k in required if not pack.get(k)]
    if missing:
        raise DigestError("content pack missing keys: " + ", ".join(missing))

    script = pack["script"]
    if not isinstance(script, list) or not 8 <= len(script) <= 40:
        raise DigestError(f"script must be a list of 8-40 lines, got {len(script) if isinstance(script, list) else type(script)}")
    normalized_script = []
    for turn in script:
        if not isinstance(turn, dict) or turn.get("speaker") not in ("a", "b") or not turn.get("line"):
            raise DigestError(f"invalid script turn: {turn!r:.200}")
        normalized_script.append({"speaker": turn["speaker"], "line": str(turn["line"]).strip()})

    pack["script"] = normalized_script
    pack["title"] = str(pack["title"]).strip()[:90]
    pack["description"] = str(pack["description"]).strip()[:220]
    pack["post_body"] = str(pack["post_body"]).strip()
    return pack


GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


def _extract_gemini_text(data: dict[str, Any]) -> str:
    """Collect text blocks from an Interactions API response.

    The response carries a ``steps`` array; model output text lives in
    steps of type ``model_output`` -> ``content`` blocks of type ``text``.
    """
    parts: list[str] = []
    for step in data.get("steps", []) or []:
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []) or []:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text", "")
                if text:
                    parts.append(text)
    return "\n".join(parts)


def _call_interactions(settings: Settings, model: str, user_payload: str) -> str:
    """One Interactions call; returns the text response."""
    full_input = build_system_prompt(settings) + "\n\n" + user_payload
    body = {
        "model": model,
        "input": full_input,
    }
    data = http.json_request(
        f"{GEMINI_BASE}/interactions",
        method="POST",
        headers={"x-goog-api-key": settings.gemini_key or ""},
        payload=body,
        timeout=240,
    )
    text = _extract_gemini_text(data)
    if not text:
        raise DigestError(f"empty response from Gemini ({model}): {json.dumps(data)[:400]}")
    return text


def call_gemini(settings: Settings, user_payload: str) -> str:
    """Call the Gemini Interactions API; on overload, fall back to the
    secondary model (validated live: 503/429 are capacity signals, not
    shape errors)."""
    if not settings.gemini_key:
        raise DigestError("GEMINI_API_KEY is not set")
    try:
        return _call_interactions(settings, settings.gemini_model, user_payload)
    except http.HttpError as e:
        if e.status in (429, 503) and settings.gemini_fallback_model != settings.gemini_model:
            print(
                f"warning: {settings.gemini_model} overloaded ({e.status}); "
                f"falling back to {settings.gemini_fallback_model}"
            )
            return _call_interactions(settings, settings.gemini_fallback_model, user_payload)
        raise


def resolve_provider(settings: Settings) -> str:
    """Which writer to use: gemini, or templated (no key)."""
    if settings.gemini_key:
        return "gemini"
    return "templated"


def _fmt(n: int) -> str:
    return f"{n:,}"


def _short_id(repo_id: str) -> str:
    return repo_id.rsplit("/", 1)[-1]


def risers(trends: dict[str, Any], previous: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Models trending today that also trended yesterday, with like/download deltas."""
    if not previous:
        return []
    prev = {m["id"]: m for m in previous.get("models", [])}
    out = []
    for m in trends.get("models", []):
        p = prev.get(m["id"])
        if not p:
            continue
        likes_delta = m["likes"] - p["likes"]
        downloads_delta = m["downloads"] - p["downloads"]
        if likes_delta > 0 or downloads_delta > 0:
            out.append(
                {
                    "id": m["id"],
                    "url": m["url"],
                    "likes_delta": likes_delta,
                    "downloads_delta": downloads_delta,
                }
            )
    return out[:5]


def templated_pack(
    settings: Settings,
    trends: dict[str, Any],
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministic content pack written from the trends data alone.

    Used when no LLM is configured (no GEMINI_API_KEY), in dry-runs, and as
    the fallback when the Gemini call fails.
    """
    models = trends.get("models", [])
    datasets = trends.get("datasets", [])
    spaces = trends.get("spaces", [])
    papers = trends.get("papers", [])
    top = models[0]["id"] if models else "nothing in particular"
    top_short = _short_id(top) if models else "the charts"
    date = trends.get("date", "")
    title = f"HF daily trends: {top_short} leads" if models else f"HF daily trends: {date}"

    body: list[str] = []
    body.append("## Today on Hugging Face")
    body.append("")
    intro = (
        f"{len(models)} models are leading the trending charts, alongside "
        f"{len(datasets)} datasets, {len(spaces)} Spaces"
    )
    if papers:
        intro += f" and {len(papers)} most-upvoted daily papers"
    intro += ". Here is the ranked rundown with the numbers behind the motion."
    body.append(intro)
    body.append("")

    body.append("## Trending models")
    for i, m in enumerate(models, 1):
        task = f", {m['pipeline_tag']}" if m.get("pipeline_tag") else ""
        body.append(
            f"{i}. **[{m['id']}]({m['url']})**{task} - "
            f"{_fmt(m['likes'])} likes, {_fmt(m['downloads'])} downloads."
        )
    body.append("")

    if datasets or spaces:
        body.append("## Datasets & Spaces")
        for d in datasets:
            body.append(f"- Dataset: **[{d['id']}]({d['url']})** - {_fmt(d['likes'])} likes.")
        for s in spaces:
            body.append(f"- Space: **[{s['id']}]({s['url']})** - {_fmt(s['likes'])} likes.")
        body.append("")

    if papers:
        body.append("## Papers worth reading")
        for p in papers:
            authors = ", ".join(p.get("authors", [])[:2])
            by = f" - {authors}" if authors else ""
            body.append(
                f"- [{p['title']}]({p['url']}){by} - {p['upvotes']} upvotes."
            )
        body.append("")

    movers = risers(trends, previous)
    if movers:
        body.append("## Risers vs yesterday")
        for m in movers:
            parts = [f"**[{m['id']}]({m['url']})**"]
            if m["likes_delta"] > 0:
                parts.append(f"+{_fmt(m['likes_delta'])} likes")
            if m["downloads_delta"] > 0:
                parts.append(f"+{_fmt(m['downloads_delta'])} downloads")
            body.append("- " + ", ".join(parts) + " since yesterday.")
        body.append("")

    body.append("Full charts change daily - back tomorrow for the next rundown.")

    script = []
    if models:
        script.append({"speaker": "a", "line": f"Welcome back! The number one trending model today is {models[0]['id']}."})
        script.append({"speaker": "b", "line": f"Nice. It has {models[0]['likes']} likes and {models[0]['downloads']} downloads."})
    for m in models[1:4]:
        script.append({"speaker": "a", "line": f"{m['id']} is also climbing the charts."})
        script.append({"speaker": "b", "line": f"Right, {m['downloads']} downloads so far."})
    for d in datasets[:2]:
        script.append({"speaker": "a", "line": f"On datasets, {d['id']} is getting attention."})
        script.append({"speaker": "b", "line": f"Yep, {d['likes']} likes already."})
    for s in spaces[:1]:
        script.append({"speaker": "a", "line": f"And the Space {s['id']} is fun to poke at."})
        script.append({"speaker": "b", "line": "Adding it to my demo list."})
    if papers:
        script.append({"speaker": "a", "line": f"On the paper front, {papers[0]['title']} is leading with {papers[0]['upvotes']} upvotes."})
        script.append({"speaker": "b", "line": "Worth a read for sure."})
    script.append({"speaker": "a", "line": "That's the digest for today. See you tomorrow."})
    script.append({"speaker": "b", "line": "Bye everyone."})
    while len(script) < 10:
        filler = len(script) % 2
        script.insert(
            len(script) - 2,
            {
                "speaker": "b" if filler else "a",
                "line": "Lots of movement on the leaderboard today, as usual.",
            },
        )

    description = (
        f"{len(models)} trending models led by {top_short}, plus {len(datasets)} datasets, "
        f"{len(spaces)} Spaces and {len(papers)} daily papers - the ranked rundown."
    )[:220]

    return {
        "title": title,
        "description": description,
        "post_body": "\n".join(body),
        "script": script,
    }


def generate_pack(
    settings: Settings,
    trends: dict[str, Any],
    *,
    stub: bool = False,
    llm_call: Callable[[str], str] | None = None,
    previous: dict[str, Any] | None = None,
    cards: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Produce the validated content pack for today's trends.

    Uses Gemini when an API key is configured (unless ``stub``); if the Gemini
    call fails for any reason, falls back to the deterministic templated
    digest so the day still publishes. A missing key is never an error.
    """
    payload = build_input(trends, cards=cards)
    provider = resolve_provider(settings)
    use_llm = provider != "templated" and not stub
    if use_llm:
        caller = llm_call or (lambda text: call_gemini(settings, text))
        try:
            pack = extract_json(caller(payload))
        except Exception as e:  # noqa: BLE001 - provider failure degrades, not dies
            print(
                f"warning: Gemini digest failed ({type(e).__name__}: {e}); "
                "using the templated fallback"
            )
            pack = templated_pack(settings, trends, previous=previous)
    else:
        pack = templated_pack(settings, trends, previous=previous)
    return validate_pack(pack)
