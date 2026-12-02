# Search Crawler

中文版本: [README.md](README.md)

A Python job-search crawler focused on Taiwanese job platforms. The project currently supports four providers: `Cake`, `104`, `Yourator`, and `WWR` (We Work Remotely, manual-only).

It can:

- search jobs by keyword
- crawl multiple pages
- extract structured job fields
- sync results to Google Sheets
- deduplicate by `job_url`
- send a human-readable summary email
- optionally send a machine-readable JSON email

## Quick Start

### 1. Install

```bash
git clone https://github.com/VanessaLin9/crawler.git
cd crawler
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### 2. Create local config

```bash
cp .env.sample .env
```

At minimum, fill in:

- `GOOGLE_SHEET_ID`
- `GOOGLE_SERVICE_ACCOUNT_JSON`
- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USERNAME`
- `SMTP_PASSWORD`
- `SMTP_FROM_EMAIL`
- `SMTP_TO_EMAIL`

If you also want a JSON notification email for another system, add:

- `MACHINE_EMAIL_ENABLED=true`
- `MACHINE_EMAIL_TO=machine-consumer@example.com`

If you do not need email yet, you can leave `SMTP_*` empty and skip the email flags.

### 3. Prepare Google Sheets

You need to:

1. Create a Google Sheet.
2. Create a Google service account JSON credential.
3. Share the sheet with the service account email as `Editor`.
4. Store the JSON file locally, for example:
   `secrets/google-service-account.json`

Example `.env` values:

```env
GOOGLE_SHEET_ID=your_google_sheet_id
GOOGLE_SERVICE_ACCOUNT_JSON=secrets/google-service-account.json
```

Optional `.env` value:

- `ENABLED_SITES`: a comma-separated allowlist for which providers `crawl-site all ...` should run
  for example `cake,104,yourator`
  single-provider runs like `crawl-site 104 ...` are not affected

If you do not specify a worksheet name, the crawler routes each provider to its own worksheet:

- `cake` -> `cake_jobs`
- `104` -> `104_jobs`
- `yourator` -> `yourator_jobs`
- `wwr` -> `wwr_jobs`

## Common Commands

Assume you already ran:

```bash
cd /path/to/search
source .venv/bin/activate
```

### List available sites

```bash
crawl-site --list-sites
```

### Crawl only, without Sheets sync or email

```bash
crawl-site cake "後端"
crawl-site 104 "後端"
crawl-site yourator "後端"
```

### WWR (We Work Remotely, manual-only)

`wwr` uses the [official We Work Remotely RSS feeds](https://weworkremotely.com/remote-job-rss-feed). It is currently **manual CLI only** and is not included in `all` mode or the GitHub Actions schedule.

Supported keyword groups:

- backend / 後端
- fullstack / 全端
- frontend / 前端
- AI group (`AI`, `LLM`, `RAG`, `GenAI`, `Prompt Engineering`, and related aliases)

Examples:

```bash
crawl-site wwr "後端"
crawl-site wwr --keywords "後端,AI"
crawl-site wwr "AI" --sync-google-sheet
```

The `AI` keyword reads both Backend and Full-Stack RSS feeds and applies item-level AI filtering. Other category keywords use their category feed directly.

Field mapping notes:

- Posted on → `content_updated_at` (`YYYY-MM-DD`)
- Apply before → `application_deadline` (from RSS `expires_at`, `YYYY-MM-DD`)
- `tags` = Category + non-empty Skills (Category first; sparse Skills is a WWR source-data reality)
- still RSS-only and manual-only; no job detail page scraping

### Crawl and sync to Google Sheets

```bash
crawl-site cake "後端" --sync-google-sheet
crawl-site 104 "後端" --sync-google-sheet
crawl-site yourator "後端" --sync-google-sheet
```

### Crawl, sync, and send summary email

```bash
crawl-site cake "後端" --sync-google-sheet --send-email-notification
crawl-site 104 "後端" --sync-google-sheet --send-email-notification
crawl-site yourator "後端" --sync-google-sheet --send-email-notification
```

### Run all supported providers

```bash
crawl-site all "後端" --sync-google-sheet --send-email-notification --send-machine-email-notification
```

This runs:

- `cake`
- `104`
- `yourator`
- `wwr` is excluded from `all` mode for now; run `crawl-site wwr ...` directly when needed

And writes to:

- `cake_jobs`
- `104_jobs`
- `yourator_jobs`

If you want `all` to run only a subset of providers, set this in `.env`:

```env
ENABLED_SITES=cake,yourator
```

With that config:

- `crawl-site all "後端"` runs only `cake` and `yourator`
- `crawl-site 104 "後端"` still works as a direct single-provider run

### Run multiple keywords

You can also crawl multiple keywords in one run:

```bash
crawl-site all --keywords "後端,全端,AI"
crawl-site cake --keywords "後端,全端"
crawl-site 104 --keywords "後端,AI"
```

Notes:

- the legacy form `crawl-site all "後端"` still works
- do not combine a positional keyword with `--keywords`
- multi-keyword runs increase request volume and email count
- `--reset-google-sheet` supports multi-keyword runs: each worksheet (`spreadsheet_id` + `sheet_name`) is reset at most once per run. Later keywords only append and deduplicate by `job_url`, preserving earlier keywords' rows from this run
- The first reset still clears that worksheet's historical rows. If a keyword has crawl issues while reset is pending, its sync is skipped and reset stays pending for a later successful keyword. After reset, later keywords with crawl issues still append valid jobs; issue-only results with no valid jobs always skip sync
- Google Sheets still deduplicates by `job_url`; the first keyword written wins

Rules:

- if `ENABLED_SITES` is not set, `all` runs every supported provider
- if `ENABLED_SITES` contains an unknown provider, the CLI exits with an error
- if `ENABLED_SITES` resolves to an empty set, `all` also exits with an error

## Default Settings

Current defaults are defined in [crawler/settings.py](crawler/settings.py):

- `max_pages = 9`
- `per_page = 20`
- `delay_seconds = 0.5`
- `timeout_seconds = 10.0`

You can override them, for example:

```bash
crawl-site cake "後端" --max-pages 5 --per-page 30
```

## Email Behavior

When `--send-email-notification` is enabled:

- the crawler syncs to Google Sheets first
- newly added jobs produce a human-readable summary email, plus a `[Crawler JSON]` email when machine email is enabled
- if crawled jobs were already in the sheet (deduped, no new rows), no summary or JSON email is sent
- if a site run fails, or a site/keyword crawl finds 0 jobs, an extra `[Crawler Alert]` email is sent to `SMTP_TO_EMAIL` with the site and the reason. Alerts do not change the JSON email format or when it is sent
- if every site hard-fails, the process exits non-zero (the GitHub Actions job is marked failed). Zero-result alerts alone do not fail the job

Notification types:

- human-readable summary email
- machine-readable JSON email
- `[Crawler Alert]` for failures or zero crawl results (uses existing `SMTP_*` settings; no new secret)

The JSON email is optional and disabled by default.

## GitHub Actions

The repo includes a workflow for running the crawler from GitHub Actions:

- [.github/workflows/crawl-jobs.yml](.github/workflows/crawl-jobs.yml)

It supports:

- `workflow_dispatch`: manual runs with configurable `keywords`
- `schedule`: daily run with the single keyword `後端`

Remember to merge Dependabot PRs regularly to keep the repository active and prevent scheduled workflows in this public repo from being automatically disabled after 60 days of inactivity. Scheduled runs alone do not count as repository activity.

The workflow runs:

```bash
python -m crawler.cli all --keywords "<keywords>" \
  --sync-google-sheet \
  --send-email-notification \
  --send-machine-email-notification
```

Manual vs scheduled behavior:

- manual runs can pass `keywords` such as `後端` or `後端,全端,AI`
- scheduled runs always use `後端` only
- multi-keyword manual runs increase request volume and email count, so test carefully before relying on them in production

Required GitHub secrets:

- `GOOGLE_SHEET_ID`
- `GOOGLE_SERVICE_ACCOUNT_JSON_CONTENT`
- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USERNAME`
- `SMTP_PASSWORD`
- `SMTP_FROM_EMAIL`
- `SMTP_TO_EMAIL`
- `MACHINE_EMAIL_ENABLED`
- `MACHINE_EMAIL_TO`

## Supported Sites

### 104

`104` requests the public search API directly with a browser UA and search-page Referer. It does not depend on the HTML search page, which can return 403, or a cookie/session bootstrap.

Notes:

- structured fields are more limited than Cake in some cases
- salary handling stays conservative and avoids guessing units when unclear

### Cake

`cake` crawls the IT jobs search flow and can extract richer structured fields from its data payloads.

### Yourator

`yourator` currently uses:

- list source: `https://www.yourator.co/api/v4/jobs?page={page}`
- detail source: `https://www.yourator.co/companies/{company}/jobs/{job_id}`

Notes:

- V1 uses a conservative local keyword match strategy on top of the public jobs list
- `content_updated_at` is normalized to `YYYY-MM-DD`
- `面議（經常性薪資達X萬元）` keeps `salary_type=negotiable` while normalizing the salary floor into `salary_min`

### WWR

`wwr` uses official We Work Remotely category RSS feeds. It does not scrape HTML search pages or job detail pages.

Source:

- [We Work Remotely RSS Feed](https://weworkremotely.com/remote-job-rss-feed)

Results sync to the shared schema in `wwr_jobs` (including `application_deadline`).

Notes:

- manual CLI only; not in `all` mode or GitHub Actions schedule yet
- Posted on → `content_updated_at`; Apply before → `application_deadline`
- `tags` = Category + non-empty Skills; sparse Skills is expected from WWR RSS
- category keywords map directly to category RSS feeds
- the `AI` keyword reads Backend + Full-Stack feeds and applies item-level AI filtering
- unsupported keywords fail closed instead of falling back to another feed

### Generic

`generic` is a fast template for experimenting with new sites:

```bash
crawl-site generic "openai" \
  --search-url-template "https://example.com/search?q={keyword}" \
  --max-pages 10 \
  --output data/example.jsonl
```

## Output

Raw crawler output is written as `.jsonl`, one line per crawled search page.

Main page-level fields include:

- `url`
- `status_code`
- `title`
- `meta_description`
- `matches`
- `links`

When syncing to Google Sheets, the data is flattened to one row per job.

## Project Structure

- `crawler/core/`: shared crawl flow and output logic
- `crawler/sites/`: site adapters
- `crawler/sites/template.py`: starter template for a new site
- `crawler/google_sheets.py`: Google Sheets sync
- `crawler/emailer.py`: email notifications
- `crawler/settings.py`: default settings

## Extending the Project

To add a new site:

1. Start from [template.py](crawler/sites/template.py).
2. Implement `build_start_urls()`.
3. Implement `parse_page()`.
4. Adjust `should_visit()` if needed.
5. Register the site in [registry.py](crawler/sites/registry.py).

## Notes

- `.env` is not committed
- `secrets/` is not committed
- `.env.sample` is only an example
- each user should use their own Google Sheet and service account
