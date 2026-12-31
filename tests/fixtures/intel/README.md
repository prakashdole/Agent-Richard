# Intelligence fixtures

Recorded on 2026-12-31 from the public endpoints listed in `docs/sources.md`, then trimmed to a
few rows each. Tests read these files; they never touch the network.

| File | Source |
|---|---|
| `arxiv_rss.xml` | rss.arxiv.org daily feed |
| `rss_openai.xml`, `atom_nvidia.xml` | company blog feeds (RSS 2.0 and Atom) |
| `hf_daily_papers.json`, `hf_models.json` | Hugging Face Hub API |
| `openrouter_models.json`, `openrouter_endpoints.json` | OpenRouter public catalogue |
| `hn_search.json` | Hacker News Algolia API |
| `github_releases.json`, `github_search.json` | GitHub REST API |
| `azure_prices.json` | Azure Retail Prices API |
| `epoch_benchmarks.zip` | Epoch AI benchmarking data, CC BY 4.0 (https://epoch.ai/benchmarks) |

`reddit_listing.json` and `x_search.json` are **hand-written** in the documented response shape.
Both services need the owner's own credentials, so no real response was recorded.
