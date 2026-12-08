# Pokémon Champions Scraper

Scrapes competitive battle metadata from [Pikalytics](https://pikalytics.com)
and [Pokémon Champions Battle Data](https://championsbattledata.com/) and outputs structured JSON for
[Pocket-Gallery](https://github.com/eurekaffeine/Pocket-Gallery) mobile apps.

## 🎯 Live API

- **Landing Page:** https://eurekaffeine.github.io/pokemon-champions-scraper/
- **Doubles Battle Meta (existing):** https://eurekaffeine.github.io/pokemon-champions-scraper/battle_meta.json
- **Doubles Per-Pokémon (existing):** https://eurekaffeine.github.io/pokemon-champions-scraper/pokemon/{dex_id}.json
- **Singles Battle Meta:** https://eurekaffeine.github.io/pokemon-champions-scraper/singles/battle_meta.json
- **Singles Per-Pokémon:** https://eurekaffeine.github.io/pokemon-champions-scraper/singles/pokemon/{dex_id}.json

## Features

- 📊 **Regulation M-D Doubles** from the Pokémon Showdown feed
- 🔄 Daily automated updates via GitHub Actions (scheduled for 02:17 UTC)
- 📱 JSON output optimized for mobile app consumption
- 🏆 Complete competitive data: moves, items, abilities, teammates
- 🔔 Optional Telegram notifications on scrape completion
- 🆔 ID-only format (no hardcoded names) for easy localization

## Data Coverage

| Data Type | Count | Source |
|-----------|-------|--------|
| Pokémon | Varies with observed usage | List API |
| Moves per Pokémon | ~10 | AI Markdown |
| Items per Pokémon | ~10 | AI Markdown |
| Abilities per Pokémon | 3-5 | AI Markdown |
| Teammates per Pokémon | Varies by usage | List API and AI Markdown |

## Quick Start

```bash
# Clone
git clone https://github.com/eurekaffeine/pokemon-champions-scraper.git
cd pokemon-champions-scraper

# Install dependencies
pip install -r requirements.txt

# Existing doubles output (URLs remain backward-compatible)
python -m src.main scrape --format doubles --limit 400 --output output

# New Battle Stadium Singles output
python -m src.main scrape --format singles --limit 400 --output output/singles

# Outputs:
#   ./output/battle_meta.json          (doubles)
#   ./output/singles/battle_meta.json  (singles)
```

## CLI Usage

```bash
# Scrape with custom limit
python -m src.main scrape --limit 100

# Scrape without per-Pokémon detail files
python -m src.main scrape --no-per-pokemon

# Skip fetching per-Pokémon details (rankings only)
python -m src.main scrape --no-details

# Scrape with Telegram notification
python -m src.main scrape --notify

# Test a single scraper
python -m src.main test-scraper --source pikalytics

# Validate output
python -m src.main validate output/battle_meta.json
```

## Data Sources

### Doubles (existing URLs)

The doubles scraper reads Pikalytics' Pokémon Champions Regulation M-D
**Showdown battle-usage** feed (format code `gen9championsvgc2026regmd`). We
use the broad online-play feed rather than the `championstournaments` feed
because it:

- represents the day-to-day battle meta rather than a smaller tournament pool,
- exposes **richer detail** (EV spreads + natures are present in the feed for a
  future enhancement), and
- does **not** split Mega forms into separate rows — which previously caused
  `dex_id` collisions (e.g. `Floette-Eternal-Mega` and `Floette-Eternal` both
  collapsing onto one id and silently overwriting each other).

Two Pikalytics endpoints are used:

1. **List API** (`/api/l/{API_PARTITION}/gen9championsvgc2026regmd-1760`)
   - Returns rankings with usage percentages, win rates, and
     (for the very top entry) embedded detail.
   - Cosmetic forms with the same app asset are combined.
   - Single request, fast.

2. **AI Markdown API** (`/ai/pokedex/gen9championsvgc2026regmd/{pokemon}`)
   - Per-Pokémon details: moves, items, abilities, teammates.
   - One request per Pokémon (rate-limited).

### Usage rate & ranking

The Showdown feed reports native Pokémon usage in its `percent` field.
`usage_rate` is that percentage converted to a 0–1 fraction, and `rank` is
assigned in descending `usage_rate` order. Raw game counts are not divided by
the sum of all Pokémon games because that would measure team-slot share rather
than the source's published Pokémon usage.

> **Teammates:** the M-D feed exposes native teammate usage percentages, which
> are preserved as 0–1 fractions.

**Update Frequency:** the scraper runs daily. Pikalytics currently serves the
live M-D feed from a legacy May API partition. Public `data_date` uses the month
of the newest dated event in the rankings when present, with the overview update
date as a fallback. `updated_at` records when the scraper generated the output.

### Singles

Singles battle data is provided by
[Pokémon Champions Battle Data](https://championsbattledata.com/), which
publishes daily snapshots of Pokémon Champions' in-game Battle Data screens
(currently Season M9 / Regulation Set M-D). It provides the official ladder
order plus moves, items, abilities, teammates, natures, and stat-point spreads. Pokémon
Champions exposes popularity as an ordinal rank rather than a percentage, so
Singles publishes the real `rank` and keeps `usage_rate = 0.0` for compatibility
with existing mobile decoders. Teammates likewise retain source ordering with
`usage = 0.0`.

Canonical Pokédex data remains authoritative for ability legality in both formats.

Singles is published additively under `/singles/`. The legacy root paths remain
doubles so existing app versions continue to receive the same format.
When manually deploying a Doubles change, `singles_from_run` can preserve the
Singles snapshot from a successful `main` run of **Scrape and Deploy** whose
artifact is still available. The scheduled workflow continues to fetch both formats.

## Output Schema

### battle_meta.json

```json
{
  "schema_version": "1.0.0",
  "updated_at": "2026-12-06T11:30:00Z",
  "season": {
    "id": "regmd",
    "name": "Regulation Set M-D",
    "format_code": "gen9championsvgc2026regmd",
    "data_date": "2026-12",
    "start_date": "2026-12-01",
    "end_date": null
  },
  "pokemon_usage": [
    {
      "rank": 1,
      "dex_id": 812,
      "name": "Rillaboom",
      "usage_rate": 0.4256
    }
  ],
  "sources": [
    { "name": "Pikalytics", "url": "https://www.pikalytics.com", "scraped_at": "..." }
  ]
}
```

### pokemon/{dex_id}.json

Uses **ID-only format** for localization:

```json
{
  "dex_id": 727,
  "name": "Incineroar",
  "form": null,
  "competitive": {
    "usage_rank": 1,
    "usage_rate": 0.5437,
    "win_rate": null,
    "moves": [
      { "id": 252, "usage": 0.99 },
      { "id": 575, "usage": 0.96 }
    ],
    "items": [
      { "id": 158, "usage": 0.56 }
    ],
    "abilities": [
      { "id": 22, "usage": 0.98 }
    ],
    "teammates": [
      { "id": 1013, "usage": 0.39 }
    ]
  }
}
```

**Note:** `moves[].id`, `items[].id`, `abilities[].id` are numeric IDs that map to your app's localized strings. No hardcoded English names in the output.

---

## 📱 Mobile App Integration

### Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /battle_meta.json` | Doubles overview (existing contract) |
| `GET /pokemon/{dex_id}.json` | Doubles details (existing contract) |
| `GET /singles/battle_meta.json` | Singles overview |
| `GET /singles/pokemon/{dex_id}.json` | Singles details |

### Example: Fetch Incineroar Data

```bash
curl https://eurekaffeine.github.io/pokemon-champions-scraper/pokemon/727.json
```

### Caching Strategy

Data is checked **daily**. Use conditional requests:

```kotlin
// Android (OkHttp)
val request = Request.Builder()
    .url(BATTLE_META_URL)
    .header("If-Modified-Since", lastFetchTimestamp)
    .build()
// 304 = use cache, 200 = new data
```

```swift
// iOS (URLSession)
let config = URLSessionConfiguration.default
config.requestCachePolicy = .useProtocolCachePolicy
```

```typescript
// HarmonyOS (ArkTS)
import http from '@ohos.net.http';
httpRequest.request(BATTLE_META_URL, {
  header: { 'If-Modified-Since': lastFetchTimestamp }
});
```

---

## GitHub Actions

### Workflows

| Workflow | Schedule | Description |
|----------|----------|-------------|
| `scrape.yml` | Daily at 02:17 UTC (10:17 a.m. China time) | Scrape and deploy to gh-pages |
| `validate.yml` | On PR | Validate schema, dry-run scrape |

### Manual Trigger

Go to **Actions → Scrape and Deploy → Run workflow** with options:
- `limit`: Number of Pokémon (default: 200)
- `notify`: Send Telegram notification (default: false)

### Secrets (Optional)

For Telegram notifications:
- `TELEGRAM_BOT_TOKEN`: Bot token from @BotFather
- `TELEGRAM_CHAT_ID`: Target chat ID

---

## Configuration

```yaml
# config.yaml
scraper:
  user_agent: "PocketGallery-Scraper/1.0"
  request_delay_ms: 1000  # Be polite to Pikalytics
  max_retries: 3
  timeout_seconds: 30

sources:
  pikalytics:
    enabled: true
```

## Form Variant ID Mapping

Some Pokémon have regional/mega forms with special IDs:

| Pokémon | Form | Dex ID |
|---------|------|--------|
| Rotom-Wash | Wash | 10009 |
| Rotom-Heat | Heat | 10010 |
| Ninetales-Alola | Alola | 10104 |
| Arcanine-Hisui | Hisui | 10229 |
| Floette-Eternal | Eternal Flower | 10061 |
| Tauros-Paldea | Combat | 10250 |
| Tauros-Paldea-Blaze | Blaze | 10251 |
| Tauros-Paldea-Aqua | Aqua | 10252 |
| Meowstic-F | Female | 10025 |
| Basculegion-F | Female | 10248 |
| Palafin-Hero | Hero | 10256 |
| Calyrex-Shadow-Rider | Shadow | 10194 |
| Mr-Rime | — | 866 |

Form variants without separate asset files (e.g., Vivillon-High Plains,
Tatsugiri-Droopy, Sinistcha-Masterpiece, Maushold-Four) map to their base form ID.
All nine Furfrou trims use `676`; Silvally's memory-dependent type forms use
`773`. Source rows sharing an asset ID are aggregated before publication.
Only recognized form names are aliased; unknown names still block publication
so invalid IDs cannot reach the apps.

### Why form IDs, not National Dex numbers?

`dex_id` (and per-Pokémon filenames `pokemon/{dex_id}.json`) use the Pocket-Gallery
**asset id**, which for form-changing Pokémon is an internal form id (e.g.
`Floette-Eternal` → `10061`, `Rotom-Wash` → `10009`), **not** the National Dex
number (Floette is #670; Rotom is #479).

This is deliberate and required by the apps:

- The apps build the request URL as `pokemon/{dex_id}.json` using the `dex_id`
  value **verbatim** (and likewise for teammate `id`s). The filename, the
  `dex_id` field, and teammate ids are a single join key.
- The apps' **local** Pokédex assets are keyed the same way — `670.json` *and*
  `10061.json` both exist locally, and `getPokemonDexById` resolves form ids via
  a dedicated form map. Champions `dex_id` is the join into that map.
- Re-keying to National Dex numbers would **break** this join and is impossible
  for multi-form species anyway (Rotom-Wash/Heat/Mow/Frost/Fan would all collide
  on `479.json`).

The human-readable form is additionally surfaced in the `form` field (e.g.
`"eternal"`, `"wash"`), but it is metadata only — the numeric id is the key.

These IDs match the Pokédex asset system used by Pocket-Gallery.

## License

MIT
