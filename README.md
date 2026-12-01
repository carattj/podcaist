# podcaist

A fully autonomous weekday digest of what is trending on Hugging Face: models,
datasets, Spaces and Daily Papers, published **only on your own GitHub Pages
website** - daily posts, and (when enabled) a two-host podcast with episode
artwork. Nothing is sent to external platforms.

The default deployment (`main`) is **keyless and account-free**: the daily post
is written deterministically from the Hugging Face API data. A free
`GEMINI_API_KEY` (Google AI Studio) upgrades the writing to Gemini; flipping
`"podcast": {"enabled": true}` adds the episode audio. Both are config
changes - no code edits.

```
cron (Mon-Fri 07:30 UTC)            GitHub Actions
  └─ pipeline/ (Python)
       fetch HF trends ─► digest ─► post + feeds ─► commit
  └─ site/ (Astro) build ─► GitHub Pages
```

## Modes

Independent switches, composable:

| Writer (first key present wins) | `podcast.enabled` | Result |
| --- | --- | --- |
| none | `false` | **Default:** templated post on Pages |
| none | `true` | Templated post + TTS episode from the templated script |
| `GEMINI_API_KEY` (free tier) | `false`/`true` | Gemini-written post (+ episode when podcast on) |
| `ANTHROPIC_API_KEY` | `false`/`true` | Claude-written post (+ episode when podcast on) |

Missing keys are never an error - the pipeline writes the templated digest.
The TTS engine is a separate switch (`"tts": {"engine": "edge" | "gemini"}` in
`site/site.config.json`); edge-tts is the free default, Gemini TTS renders the
whole two-host conversation in one multi-speaker call.

## Repository layout

| Path | Purpose |
| --- | --- |
| `pipeline/src/podcaist/` | Python pipeline (fetch, digest, TTS, covers, feeds, demo, CLI) |
| `pipeline/data/` | Committed daily archives: `trends-*.json`, `pack-*.json` |
| `site/` | Astro blog (posts in `src/content/posts/`, audio in `public/audio/`) |
| `site/public/episodes/`, `site/public/audio/` | Episode art/audio (podcast mode) |
| `site/site.config.json` | Single source of identity: site URL, title, hosts, podcast flag |
| `.github/workflows/daily.yml` | Cron + dispatch + push: generate → deploy |
| `.github/workflows/demo-audio.yml` | Manual voice-audition runs (artifact download) |
| `scripts/make_cover.py` | Regenerates the show cover art (stdlib only) |

## CLI

```bash
uv sync                          # install (pipeline)
uv run podcaist generate         # full daily run (fetch → digest → feeds)
uv run podcaist generate --dry-run   # offline stub run (fixture data)
uv run podcaist rss              # rebuild blog.xml (and podcast.xml if enabled)
uv run podcaist demo-audio       # voice audition: script → mp3 (no site, no cron)
```

## Local development

```bash
# pipeline tests (no install needed)
cd pipeline && PYTHONPATH=src python -m unittest discover -s tests
# or, with the dev group installed:
cd pipeline && uv run pytest

# site
cd site && npm install && npm run dev   # → http://localhost:4321/podcaist
```

Note: `site/package-lock.json` must only contain `registry.npmjs.org` URLs.
On a machine whose npm registry is a private mirror, `npm install` rewrites
the lockfile's `resolved` URLs to that mirror - do not commit that state
(the deploy workflow has a guard that fails fast with an explanatory error).

## Testing the voices (demo-audio)

Audition the two-host TTS pipeline without enabling the podcast and without
touching the site:

```bash
uv run podcaist demo-audio                                  # bundled sample, config voices
uv run podcaist demo-audio --script myscript.txt            # your own script
uv run podcaist demo-audio --voice-a en-US-AvaMultilingualNeural --voice-b en-US-BrianMultilingualNeural
uv run podcaist demo-audio --engine gemini --voice-a Kore --voice-b Puck   # Gemini multi-speaker TTS
```

Script format - each line is `A: ...` or `B: ...` (host names also work;
unprefixed lines continue the previous turn, so wrapped chatbot output pastes
cleanly; a JSON array of `{"speaker", "line"}` objects is also accepted). To
have any chatbot produce it, ask:

> Write a short two-host podcast dialogue about TOPIC, 10-16 lines, 1-2
> sentences per line, alternating hosts. Format every line exactly as
> "A: ..." or "B: ...". No stage directions, no emojis, no sound effects.

Or use the **demo-audio** workflow (Actions tab → demo-audio → Run workflow):
pick the `engine` input, paste a script (or leave empty for the bundled one)
and it renders - `edge` runs three voice pairs, `gemini` renders the site's
Gemini voices - into one downloadable artifact. Note: both engines need
internet access from a connected machine or the GitHub runner; the `--stub`
flag only checks the plumbing offline.

## Environment variables

| Variable | Used by | Required |
| --- | --- | --- |
| `GEMINI_API_KEY` | Gemini digest + Gemini TTS | optional (free tier; aistudio.google.com/apikey) |
| `ANTHROPIC_API_KEY` | Claude digest | optional (Gemini wins if both are set) |
| `PODCAIST_GEMINI_MODEL`, `PODCAIST_CLAUDE_MODEL` | digest | no (defaults in code) |
| `PODCAIST_ROOT` | local test rigs | no |

## Design notes

- **No SDK dependencies** - the pipeline talks plain JSON/HTTP (stdlib
  `urllib`); the only runtime dependency is `edge-tts` (podcast mode).
- **Deterministic artifacts** - front matter and feeds are composed in Python,
  never by the LLM; the LLM (when configured) provides content only, validated
  against a schema. The templated digest adds a "Risers vs yesterday" section
  computed from the committed archives.
- **Site-only publishing** - everything the pipeline produces (posts, feeds,
  audio, episode art) is served by your own GitHub Pages site; no external
  platform integration exists in the codebase.
- **Fail loudly** - generation failures fail the job; GitHub emails you.
- **Idempotent** - re-running `generate` for the same date is a no-op.
- **Archive** - every run commits a snapshot of HF trends, building a unique
  time-series dataset of what trended when.

See `SETUP.md` for the launch checklist and the podcast-mode upgrade path.
