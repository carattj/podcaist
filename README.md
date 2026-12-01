# podcaist

A fully autonomous weekday digest of what is trending on Hugging Face: models,
datasets, Spaces and Daily Papers, published as a daily post on GitHub Pages.

The default deployment (this branch, `main`) is **keyless and account-free**:
the daily post is written deterministically from the Hugging Face API data - no
LLM key, no messaging accounts, no cost. The complete version - Claude-written
digest, two-host TTS podcast, dated episode art, Telegram/Bluesky/YouTube/
LinkedIn publishing - lives on the **`full`** branch and is one merge away.

```
cron (Mon-Fri 07:30 UTC)            GitHub Actions
  └─ pipeline/ (Python)
       fetch HF trends ─► digest ─► post + blog.xml ─► commit
  └─ site/ (Astro) build ─► GitHub Pages
  └─ publish step: no-op while "publish": {"enabled": false}
```

## Modes

Two independent switches, composable:

| LLM key (`ANTHROPIC_API_KEY`) | `podcast.enabled` | Result |
| --- | --- | --- |
| absent | `false` | **Lite (this branch's default):** templated post on Pages, no notifications |
| absent | `true` | Templated post + TTS episode from the templated script (works, plainer dialogue) |
| set | `false` | Claude-written post (+ publishers if enabled) |
| set | `true` | **Full version:** Claude post + edge-tts episode + all publishers |

A missing key is never an error - the pipeline writes the templated digest.
Publishing is likewise opt-in (`"publish": {"enabled": ...}` in
`site/site.config.json`, per-platform secrets on top). Upgrading: add the
`ANTHROPIC_API_KEY` secret, set `"podcast": {"enabled": true}` and
`"publish": {"enabled": true}`, merge `full`. No code changes.

## Repository layout

| Path | Purpose |
| --- | --- |
| `pipeline/src/podcaist/` | Python pipeline (fetch, digest, TTS, RSS, publishers, CLI) |
| `pipeline/data/` | Committed daily archives: `trends-*.json`, `pack-*.json` |
| `site/` | Astro blog (posts in `src/content/posts/`) |
| `site/public/episodes/`, `site/public/audio/` | Episode art/audio (full mode only) |
| `site/site.config.json` | Single source of identity: site URL, title, hosts, podcast flag |
| `.github/workflows/daily.yml` | Cron + dispatch + push: generate → deploy → publish |
| `scripts/make_cover.py` | Regenerates the show cover art (stdlib only) |

## CLI

```bash
uv sync                          # install (pipeline)
uv run podcaist generate         # full daily run (fetch → digest → feeds)
uv run podcaist generate --dry-run   # offline stub run (fixture data)
uv run podcaist publish          # socials - no-op while publish.enabled=false
uv run podcaist rss              # rebuild blog.xml (and podcast.xml when enabled)
uv run podcaist demo-audio       # voice audition: script → mp3 (no site, no cron)
uv run podcaist auth-youtube     # one-time Google OAuth → YOUTUBE_REFRESH_TOKEN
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

## Environment variables

| Variable | Used by | Required |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | Claude digest | optional (absent = templated digest) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT` | Telegram notification | optional, off by default (`publish.enabled`) |
| `BLUESKY_IDENTIFIER`, `BLUESKY_APP_PASSWORD` | Bluesky | optional, off by default (`publish.enabled`) |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` | YouTube | optional, full mode only |
| `LINKEDIN_ACCESS_TOKEN`, `LINKEDIN_AUTHOR_URN` | LinkedIn | optional, full mode only |
| `PODCAIST_CLAUDE_MODEL` | digest | no (default `claude-haiku-4-5`) |
| `PODCAIST_ROOT` | local test rigs | no |

Publishing is doubly opt-in: the `publish.enabled` master switch (off in lite)
plus per-platform secrets. A platform without either is skipped, never
mandatory, and never blocks the site (which is the source of truth).

## Testing the voices (demo-audio)

Audition the two-host TTS pipeline without enabling the podcast and without
touching the site:

```bash
uv run podcaist demo-audio                                  # bundled sample, config voices
uv run podcaist demo-audio --script myscript.txt            # your own script
uv run podcaist demo-audio --voice-a en-US-AvaMultilingualNeural --voice-b en-US-BrianMultilingualNeural
```

Script format - each line is `A: ...` or `B: ...` (host names `Aria:`/`Miles:`
also work; unprefixed lines continue the previous turn, so wrapped chatbot
output pastes cleanly; a JSON array of `{"speaker", "line"}` objects is also
accepted). To have any chatbot produce it, ask:

> Write a short two-host podcast dialogue about TOPIC, 10-16 lines, 1-2
> sentences per line, alternating hosts. Format every line exactly as
> "A: ..." or "B: ...". No stage directions, no emojis, no sound effects.

Or use the **demo-audio** workflow (Actions tab → demo-audio → Run workflow):
paste a script (or leave empty for the bundled sample) and it renders the
same script with three voice pairs into one downloadable artifact for
back-to-back comparison. Note: edge-tts needs internet access to
Microsoft's TTS service, so run this from a connected machine or via the
GitHub workflow - the `--stub` flag only checks the plumbing offline.

## Design notes

- **No SDK dependencies** - the pipeline talks plain JSON/HTTP (stdlib
  `urllib`); the only runtime dependency is `edge-tts` (full mode).
- **Deterministic artifacts** - front matter and feeds are composed in Python,
  never by the LLM; the LLM (when configured) provides content only, validated
  against a schema. The templated digest adds a "Risers vs yesterday" section
  computed from the committed archives.
- **Fail loudly, publish softly** - generation failures fail the job; social
  publishing failures never block the site/RSS (source of truth).
- **Idempotent** - re-running `generate` for the same date is a no-op.
- **Archive** - every run commits a snapshot of HF trends, building a unique
  time-series dataset of what trended when.

See `SETUP.md` for the launch checklist and the full-version upgrade path.
