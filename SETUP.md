# SETUP - launching podcaist (lite version)

This is the golden path for the `main` branch: **a daily post on your GitHub
Pages website**. No paid API, no LLM key, no messaging accounts, no secrets.
Estimated time: ~10 minutes. Extras and the full version are in steps 6-7.

## 1. Edit site/site.config.json (2 min)

- `siteUrl`: your future GitHub Pages URL,
  e.g. `https://YOUR-USERNAME.github.io/podcaist` (no trailing slash).
- `author`, `title`, `tagline`, `description`: taste.
- Leave `"publish": {"enabled": false}` and `"podcast": {"enabled": false}`
  as they are - those are the switches for step 7.

## 2. Push the repo to GitHub (3 min)

```bash
git remote add origin git@github.com:YOUR-USERNAME/podcaist.git   # skip if already set
git push -u origin main full    # main = lite (default), full = complete version
```

If the remote already holds an earlier history (you pushed before the local
history was rewritten), force-push instead:

```bash
git push --force -u origin main full
```

(Old commits stay briefly reachable by SHA in past Actions runs; for a
personal repo the force-push covers the practical exposure.)

Keep the repo **public**: free Actions minutes, free GitHub Pages. `main` must
stay the default branch - GitHub only runs scheduled workflows on the default
branch.

## 3. No secrets needed

The daily run is keyless and account-free: the post is written
deterministically from the HF API data. If a run ever fails, GitHub emails
you automatically - that is your only "notification", and it is built in.

## 4. Enable GitHub Pages (1 min)

Repo → Settings → Pages → Source: **GitHub Actions**.

Trigger the first run: Actions tab → **daily** → **Run workflow** → branch
`main`. Verify the site, the post and `blog.xml` at your URL.

How triggers work: the cron (Mon-Fri ~07:30 UTC) and "Run workflow" both run
the full chain - generate post → commit → deploy. A plain push to `main` only
builds and deploys existing content (no new post). Re-runs on the same day
are safe: generation is idempotent.

## 5. Verify a real weekday run

Next Mon-Fri ~07:30 UTC the workflow runs by itself. Check the Actions
summary: post generated → site deployed → publish step prints
`publishing disabled - post-only mode`. Your website has a new post - that
is the whole pipeline in lite mode.

## 6. Optional extras (any time, no code changes)

- **Telegram notification** - when you get an account:
  1. In Telegram, message **@BotFather** → `/newbot` → copy the bot token.
  2. Open a chat with your bot and press **Start** (bots cannot DM you
     until you do).
  3. Get your numeric user id from **@userinfobot**.
  4. Add secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT` (your user id for a
     DM; `@channelusername` + bot-as-admin for a channel).
  5. Set `"publish": {"enabled": true}` in `site/site.config.json` and push.
- **Bluesky** - works in lite mode too: app password in Bluesky settings,
  secrets `BLUESKY_IDENTIFIER` + `BLUESKY_APP_PASSWORD`, plus the same
  `publish.enabled` flip.

## 7. Upgrading to the full version (when you get an Anthropic API key)

The `full` branch contains the complete pipeline: Claude-written digest,
two-host edge-tts episode, dated per-episode cover art, podcast RSS,
Telegram channel audio + YouTube render/upload + Bluesky + LinkedIn.

1. Get an API key at https://console.anthropic.com (prepaid credits; the
   digest costs ~$0.04/day with Claude Haiku). Add the `ANTHROPIC_API_KEY`
   secret.
2. Merge `full` into `main`: `git merge full`.
3. In `site/site.config.json`, set `"podcast": {"enabled": true}` (and
   `"publish": {"enabled": true}` if you want socials), pick host names and
   voices (`edge-tts --list-voices | grep en-US`). Audition pairs first:
   Actions tab → **demo-audio** → Run workflow renders your script with
   three voice pairs into one artifact to compare back-to-back (or
   `uv run podcaist demo-audio --voice-a ... --voice-b ...` locally).
4. Deploy day-one pieces:
   - **Podcast directories** (feed: `SITE_URL/podcast.xml`): Spotify via
     https://podcasters.spotify.com, Apple via
     https://podcastsconnect.apple.com, Podcast Index via
     https://podcastindex.org/add. All free, one-time submissions.
   - **Cover art**: `site/public/cover.png` (PNG, 1400x1400) - replace or
     regenerate via `python3 scripts/make_cover.py`. Per-episode dated art
     is automatic.
   - **YouTube**: GCP project → YouTube Data API v3 → OAuth "Web application"
     client with redirect `http://localhost:8975` → secrets
     `GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET` → locally
     `uv run --project pipeline podcaist auth-youtube` → paste
     `YOUTUBE_REFRESH_TOKEN`.
   - **LinkedIn**: best-effort; developer app with the "Share on LinkedIn"
     product (review can take days/be declined) → `LINKEDIN_ACCESS_TOKEN` +
     `LINKEDIN_AUTHOR_URN`. Tokens expire after ~60 days; the pipeline skips
     with a warning when they do.

## Optional (any mode)

- **Custom domain**: Settings → Pages → Custom domain; four `A` records
  (`185.199.108-111.153`) for an apex domain or one `CNAME` to
  `YOUR-USERNAME.github.io` for a subdomain, then update `siteUrl` in
  `site/site.config.json` (feeds and links all derive from it). Decide
  **before** submitting to podcast directories.
- **Cadence**: edit the cron in `.github/workflows/daily.yml`
  (e.g. `30 7 * * *` for 7 days/week).
- **LLM model** [full]: set `PODCAIST_CLAUDE_MODEL` to switch the digest
  writer.
