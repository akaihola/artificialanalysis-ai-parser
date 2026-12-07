# artificialanalysis-ai-parser

This fork adopts only the Artificial Analysis data parsing from upstream and repurposes the repository for an interactive [intelligence-vs-cost visualization](https://akaihola.github.io/artificialanalysis-ai-parser/intelligence-vs-cost.html).

Parser for [artificialanalysis.ai](https://artificialanalysis.ai) — extracts AI model data (pricing, benchmarks, speed) **without an API key**.

## Why?

The idea started from [demianarc/artificialanalysisscrapper](https://github.com/demianarc/artificialanalysisscrapper) — a Python scraper that fetched model data from the Artificial Analysis Next.js RSC endpoint. It was a clever approach: the site's React Server Components stream exposed the full dataset (`hostsModels`) in a single 10 MB response, no authentication needed.

However, after the site's redesign ("A new look for Artificial Analysis"), the old line-based parser broke completely. The RSC format changed from simple `key:value` pairs to a chunk-referenced wire format with `I[...]` inline references and `$c:props:...` circular links.

In August 2026 the site changed its data model again. The `hostsModels` key is gone. The data now lives in a `rows` array with camelCase field names. The new data also contains two useful metrics: the cost to run one benchmark task, and the median end-to-end response time.

In November 2026 the pages began embedding only current models as `initialRows`
and `initialModels`. The parser follows each page's public data manifest to get
the complete leaderboard, including deprecated models. It decrypts the AES-GCM
payload using the key published in that page, then decompresses its gzip JSON.
Benchmark scores now live in a nested `scores` object. The current feeds no
longer provide the former end-to-end response-time measurement. The parser
instead estimates a 500-token response as time to the first answer token,
including thinking, plus `500 / outputSpeed`. Estimates are marked `≈` in the
chart details and table. Historical reported totals retain precedence. Models
missing either timing component remain unknown and pass the chart's time filter.

On November 14, the leaderboard feeds stopped including model variant slugs.
The parser now obtains them from the public [model catalog]. It joins model
scores by model ID and provider rows by the longest matching model name within
the same release, preserving separate reasoning efforts. Unknown or ambiguous
matches stop the refresh and preserve the previous output.

The Python parser in this project:

- **Extracts** complete provider and model arrays through the page manifests,
  while retaining support for earlier RSC dumps
- **Deduplicates** ~1,100 host-model pairs down to ~470 unique models. Endpoints with both token prices known and at least one positive price rank first. Among those, it prefers the model creator's endpoint, then the lowest cost per task. The chosen endpoint supplies the provider and prices
- **Joins** model-level data from the models leaderboard: benchmark scores, cost per task and performance (one value per model variant), plus the family, lab and release date from the release metadata in the same stream
- **Cleans** the output to only essential fields (pricing, IQ, speed, cost per task, response time, context window)
- **Outputs** `models.json` — about 450 models with pricing, ready for downstream use

The Python script uses the [cryptography package] for the public data payloads.

## Quick start

### Python

```bash
python3 -m pip install -r requirements.txt
python3 artificialanalysis.ai-parser.py --minimal --pretty
```

### Output

Example output from an earlier run; the counts change with the data:

```
Downloading RSC data from https://artificialanalysis.ai/leaderboards/providers?_rsc=hgvan ...
Downloaded 2,496,605 bytes
Extracted 1105 raw entries (host-model pairs)
Deduplicated to 411 unique models
Models with pricing: 388

Saved 388 models to models.json (240,799 bytes)

Top model: Claude Opus 5 (max) (Anthropic)
  IQ: 63.05 | Coding: None | Math: None
  Price: $5.00 in / $25.00 out
  Speed: 59 tok/s
```

## models.json structure

Models from a successful live Artificial Analysis scrape share the same
`scraped_at` ISO 8601 timestamp in UTC. Replaying a saved Artificial Analysis
dump omits it.

Each entry:

| Field | Description |
|---|---|
| `name` | Model name |
| `creator` | AI lab / company |
| `provider` | The API host that the prices come from |
| `slug` | URL-friendly identifier of the model variant (AA model slug) |
| `family` | AA release slug that groups the effort variants of one model, e.g. `claude-opus-5-5` |
| `family_name` | AA release name, e.g. "Claude Opus 5.5" |
| `lab` | Creator slug from the AA release, e.g. `anthropic` |
| `lab_name` | Creator name from the AA release |
| `released` | Release date, `YYYY-MM-DD` |
| `effort` | Reasoning effort parsed from the AA model name: `minimal`, `low`, `medium`, `high`, `xhigh` or `max`; `none` for "Non-reasoning" and other non-reasoning models; `default` for reasoning models without an effort |
| `effort_order` | Sort key for `effort`: none 0, minimal 10, low 20, medium 30, default 35, high 40, xhigh 50, max 60 |
| `intelligence_index` | AA Intelligence Index score |
| `coding_index` | SciCode score scaled to 0–100, joined from the models leaderboard |
| `terminalbench_v4_0` | Terminal-Bench v4.0 score scaled to 0–100, joined from the models leaderboard; null when unavailable |
| `livebench_coding` | LiveBench Coding average, 0–100; null without a reviewed model/effort match |
| `livebench_agentic_coding` | LiveBench Agentic Coding average, 0–100; null without a reviewed model/effort match |
| `livebench` | Source model, release, commit, retrieval time, effort, revision, agent, and completed/expected subtasks; null when unmatched |
| `math_index` | AIME 2025 math contest score (0–100). The site removed its Math Index, so this is the stand-in |
| `cost_per_task` | Cost to run one task of the AA Intelligence Index suite (USD), model-level (AA's representative host and price) |
| `price_1m_input_tokens` | Input price per 1M tokens (USD) |
| `price_1m_output_tokens` | Output price per 1M tokens (USD) |
| `price_1m_cache_hit` | Cache hit price per 1M tokens (USD) |
| `blended_price_3_1` | Blended price at 3:1 input:output ratio |
| `context_window_tokens` | Context window size |
| `output_tokens_per_second` | Generation speed, model-level |
| `time_to_first_token_ms` | Latency to first token, model-level |
| `e2e_response_time_s` | Model-level reported total, or estimated seconds for a 500-token answer including thinking time |
| `e2e_response_time_estimated` | True when derived from first-answer latency and output speed; false for reported or unavailable values |
| `reasoning` | Whether it's a reasoning model |
| `open_weights` | Whether weights are open |
| `deprecated` | Whether Artificial Analysis marks the model as deprecated |

## Data coverage

| Metric | Coverage |
|---|---|
| Pricing (input/output) | 100% (442/442) |
| Intelligence Index | 25% |
| Family, lab, release date, effort | 100% |
| Cost per task | 25% |
| End-to-end response time | 89% (393/442, estimated) |
| Speed (tok/s) | 89% |

Coverage above is from 2026-11-11 and includes deprecated models. Artificial
Analysis publishes a model-level `cost_per_task` for a subset of models. Models
without a benchmark score or a positive task cost are excluded from that chart;
unknown response times remain eligible.
Only two models currently have both an AIME 2025 score and a positive task cost
(one is deprecated). The Math chart requires three points and therefore shows
its insufficient-data explanation; the table can still show individual results.

## How it works

```text
artificialanalysis.ai
  └─ /leaderboards/providers?_rsc=hgvan
       └─ Next.js RSC stream (text/x-component)
            └─ manifest: public /data/<hash>.txt path and decryption key
                 └─ AES-GCM → gzip → complete JSON array
                      └─ Deduplicate by model slug (prefer the creator's own API)
                           └─ Clean & output models.json
```

The RSC endpoint requires specific headers (`rsc: 1`, `next-router-state-tree`, `next-url`) but no cookies or authentication.

## Limitations

- **No API key = fragile.** RSC and its public data manifests are internal site
  mechanisms. Changes to their paths, decoding or field names may require an update.
- **Placeholder values.** The RSC stream marks missing values with strings such as `"$undefined"`. The parser turns them into `null`. Some entries hold a reference string instead of a nested object. Deduplication keeps one endpoint per model: priced endpoints beat unpriced ones, then the model creator's own endpoint wins, then the lowest host cost per task (a missing one sorts last). A priced endpoint has two known, finite, nonnegative token prices, with at least one positive. Input-only and output-only charges count. Models without a priced endpoint, including those priced zero at every host, are dropped.
- **Official API is preferred** for production use. This parser is a workaround for when you don't have (or don't want) an API key. See [artificialanalysis.ai/documentation](https://artificialanalysis.ai/documentation) for the free API tier (1,000 req/day).

## Companion: the intelligence vs cost page

`intelligence-vs-cost.html` plots AI models by score and cost, in the style of the "Cost vs intelligence" chart on [slopalytics.com](https://slopalytics.com/). Each point is one model variant (one reasoning effort level), and a line joins the variants of one model family. The X axis shows the cost to run one benchmark task (USD, log scale by default). The Y axis shows the AA Intelligence Index. A dashed line marks the Pareto frontier: the variants that give the highest score for the money.

The sidebar picks the model families and reasoning levels to plot, a subscription plan for Claude and for Codex, and a maximum response time. With a plan picked, the X axis shows the effective cost per task: the page scales the API cost of Anthropic models, and of OpenAI models that are not open weights, by the plan's monthly fee divided by the API value of its allowance. Hover over a point for its details. Click it to pin it, then hover over another point to compare the two. The selection, benchmark, plans, response time limit and chart options are kept in the page URL, so a link shows the same chart. Zoom Y to Pareto is the exception: it lasts only for the visit.

The Y axis can show six scores: the Intelligence Index, SciCode, the AIME 2025 math contest score, Terminal-Bench v4.0, LiveBench Coding, or LiveBench Agentic Coding. Use the benchmark tabs in the page header to switch. The Pareto line follows the selected score.

Coding uses SciCode scaled to 0–100 because the models feed no longer supplies
the former composite Coding Index. These scores are not historically comparable.
Only models with SciCode scores appear in the Coding view. The `coding_index`
JSON key and `?metric=coding_index` link remain supported. The cost axis still
uses Intelligence Index task costs. A refresh with no chart-eligible SciCode
scores fails before replacing `models.json`, preserving the last usable data.

[Terminal-Bench v4.0](https://artificialanalysis.ai/evaluations/terminalbench-v4-0)
scores are downloadable in the models leaderboard data as
`scores["terminalbench-4-0"]` (formerly `terminalBench40`). The parser joins by exact model slug and scales fractions to
0–100. Zero is a valid score; missing scores are null and excluded from this
view. Select it with its tab or `?metric=terminalbench_v4_0`.
The cost axis still uses Intelligence Index task costs, including any selected
subscription estimate. The response time filter uses the existing response-time
measurements, not Terminal-Bench task durations. This is internal page data,
not a supported CSV export or public API contract.

### LiveBench coding scores

The parser downloads the official [LiveBench score CSV] and [category map]
for release `2026_06_25` from the site's original benchmark archive. The previous
`LiveBench/new-livebench` GitHub source returned 404 on 2026-11-11. The release date
describes the benchmark, not the last model addition. Each joined result records
the source URLs, retrieval time, CSV SHA-256 and category JSON SHA-256 in
`livebench`, including in `--minimal` output. Category JSON is hashed after
serialization with sorted keys and compact separators. `commit` is null for
archive downloads; historical snapshots with a Git commit remain supported.

Coding averages `code_generation` and `code_completion`. Agentic Coding averages
`javascript`, `typescript`, and `python`. These scores already use 0–100;
they are not multiplied by 100 or combined with SciCode. As in the
[official aggregation](https://github.com/LiveBench/new-livebench/blob/main/src/Table/Averaging.js),
missing subtasks are skipped. Zero is valid, and an entirely missing category
is null. The table and tooltips display completed/expected subtask counts so
partial results remain visible.

Select `?metric=livebench_coding` or `?metric=livebench_agentic_coding`, or use
the tabs. Both views use the same model selection, Pareto calculation, and
response-time filter. Their cost axis is the AA
Intelligence Index task cost with the selected subscription adjustment, and
the response time uses AA's timing data for a 500-token estimate. Neither measures LiveBench evaluation
cost or duration.

The initial explicit mapping covers GPT-6 Astra max, GPT-5.6 Sol/Terra/Luna max,
Gemini 3.8 Flash high, and DeepSeek V4.1 Flash max. Identities and effort were
checked against LiveBench's
[model metadata](https://github.com/LiveBench/new-livebench/blob/bc7d9c1787d85ce521304fc0472fd8c25b117f75/src/Table/modelLinks.js)
and AA's model labels and slugs. Scores are never copied to other effort levels.
Fable 5.1's AA fallback variant and GLM-5.3's unspecified LiveBench effort are
not verified equivalents, so they remain unmatched. Other unreviewed IDs are
reported during refresh. Source coverage is broader than the current join.
`agent` and `model_revision` are null when the source does not supply them;
DeepSeek V4.1 Flash's published revision is retained.

The existing daily refresh command includes LiveBench automatically. Failed
acquisition, invalid schema/scores, conflicting duplicate rows or mappings,
or no chart-eligible scores in either added category abort before replacing
`models.json`. Unknown IDs are skipped and reported. Existing benchmark fields
and metric URLs retain their meanings; older JSON without LiveBench fields
still works in the page.

To reproduce a snapshot offline, supply all three LiveBench files alongside
the AA dumps. The metadata JSON contains `release`, an ISO 8601 `retrieved_at`
with timezone, and either the historical 40-character `commit`, or `commit: null`
with `source_url`, `categories_url`, `source_sha256` and `categories_sha256`.
Retain the original files and retrieval time; archive hashes are checked before
parsing. The raw page's initial arrays omit deprecated models: save the bytes
returned by `fetch_rsc()` to include the decoded full data for offline replay.

```bash
python3 artificialanalysis.ai-parser.py --minimal --pretty \
  --file providers.rsc --models-file models.rsc \
  --livebench-file livebench.csv \
  --livebench-categories-file livebench-categories.json \
  --livebench-metadata-file livebench-metadata.json
```

The focused fixtures under `tests/fixtures/` contain selected official rows and
category definitions; their metadata records the source commit and retrieval.
The parser tests use them (see [Tests](#tests)).

Besides the benchmark tabs, the plan selectors, Show deprecated and Zoom Y to Pareto, the page adds a filter that slopalytics does not have: **maximum end-to-end response time**. Reasoning models can think for minutes before they answer. Move the slider to fade out models that are slower than your limit. The page then computes the Pareto line again from the models that remain. This shows you the best value models that are also fast enough for your use case.

Current response times use model-level `timeToFirstAnswerToken + 500 / outputSpeed`.
Time to the first answer includes thinking; ordinary time to the first token can
exclude it and is not used as a replacement. The estimate represents a fixed
500-token answer rather than an Intelligence Index task. It is not the former
reported median: current source timing aggregates can differ from historical
measurements. The `≈` marker identifies this distinction. A refresh with no
usable timings among current models with an Intelligence score and positive
task cost fails before replacing the dataset.

To use the page:

1. Run the parser to create `models.json`.
2. Start a web server in this folder: `python3 -m http.server`.
3. Open `http://localhost:8000/intelligence-vs-cost.html`.

The sidebar lists the model families that have cost data: the curated Frontier and Notable lists, and every other family under "Show all models". Click a family to show or hide it. Type in the search box, or press `/`, to find a family by name or lab. Right-click a family or a point, or long-press it on a touch screen, for more options, such as showing only one lab.

The buttons at the right of the header switch between light and dark themes, download the chart as a PNG image, show the whole page full screen, and replace the chart with a table of the same variants. The table lists every score, the cost per task and the response time, sorted by the selected benchmark. The `?` button opens the help text, and the `…` button turns the family labels on or off and clears highlights.

On a phone, or in a window 900 pixels wide or less, the sidebar moves into a full-screen sheet behind the "Models" button, together with the plan selectors, the response time slider and the Labels toggle. The PNG, full-screen and `…` buttons are not shown at this width. A two-column legend under the chart takes the place of the labels. Tap near a point to see its details in a card at the bottom of the screen.

The page has no build step and no script dependencies; it loads the DM Sans font from Google Fonts. It also has tooltips, keyboard navigation, and light and dark themes.

## Tests

Install [the parser dependencies] first, then run the parser tests:

```bash
python3 -m unittest tests.test_parser -v
```

The browser tests in `tests/test_ui.py` drive `intelligence-vs-cost.html` in Chromium and
Firefox with [Playwright for Python](https://playwright.dev/python/). The test fixture serves
this folder with `http.server` on a free port. Most tests replace `models.json` with a small
fixture, so their expected values do not change when the data does; one smoke test loads the
real `models.json`. Run the parser and browser tests together with a pinned Playwright
version (the live-data smoke tests were last run with 1.64):

```bash
uv run --with-requirements requirements.txt --with 'playwright~=1.64.0' python3 -m unittest discover -s tests -v
```

Pin the Playwright version whose browser builds are installed: an unpinned `--with playwright`
can pick a release that expects other builds. Without Playwright,
`python3 -m unittest discover -s tests -v` runs the parser tests and skips the browser tests.
Only if the matching Chromium and Firefox builds are missing, install them once with
`uv run --with 'playwright~=1.64.0' playwright install chromium firefox`.

## Recommended agent skills

Working on this repository with a coding agent goes better with these skill
collections. They are not part of the repository; clone them into
`.agents/vendor/`, link the skills from `.agents/skills/` and `.claude/skills/`,
and keep them out of Git:

- [mattpocock/skills](https://github.com/mattpocock/skills): the skills in its
  `.claude-plugin/plugin.json`.

## License

GPL-3.0 — Copyright (C) 2026 Anton Maurer

## Credits

- Original scraping concept by [demianarc/artificialanalysisscrapper](https://github.com/demianarc/artificialanalysisscrapper)
- Model data source: [artificialanalysis.ai](https://artificialanalysis.ai)

[cryptography package]: https://cryptography.io/
[LiveBench score CSV]: https://livebench.ai/v1/table_2026_06_25.csv
[category map]: https://livebench.ai/v1/categories_2026_06_25.json
[the parser dependencies]: requirements.txt
[model catalog]: https://artificialanalysis.ai/models
