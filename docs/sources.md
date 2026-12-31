# Sources

Checked on **2026-12-31** with a plain client, before the adapter was relied on. "Personal use"
below means Richard stores a title, link, date and short excerpt on this computer for its owner,
links back to the original and republishes nothing.

## Live, keyless

| Source | URL | Auth and limits | Terms note | What Richard takes |
|---|---|---|---|---|
| arXiv cs.LG, cs.CL, cs.AI, cs.CV | `rss.arxiv.org/rss/cs.LG+cs.CL+cs.AI+cs.CV` | none. ToU: 1 request per 3 s, one connection. Feed updates daily | [API terms](https://info.arxiv.org/help/api/tou.html) allow storing metadata and building discovery tools; no PDF redistribution | title, abstract, authors, link; keeps ≤150 relevant papers per fetch. Every 6 h |
| Hugging Face daily papers | `huggingface.co/api/daily_papers` | none. 500 requests / 5 min (header) | public Hub API | abstract, upvotes, code link, organisation. Every 6 h |
| Hugging Face models (trending; newest per watched organisation) | `huggingface.co/api/models` with `expand[]` | none, same limit | public Hub API | id, task, licence, safetensors parameter count, config type, likes. Re-quantised copies skipped. Every 6 h |
| OpenRouter model listing | `openrouter.ai/api/v1/models` | auth optional per [docs](https://openrouter.ai/docs/api_reference/models) | Terms forbid scraping the site; Richard calls only the documented catalogue API | context, modalities, per-token prices, date listed. Labelled "OpenRouter listing". Benchmark fields are ignored. Every 12 h |
| OpenRouter provider prices | `…/models/{author}/{slug}/endpoints` | same | same | per-provider prices for up to 15 used or watched models. Daily |
| GitHub releases (vLLM, SGLang, llama.cpp, TensorRT-LLM, flash-attention, Ollama, Triton, LMDeploy) | `api.github.com/repos/{repo}/releases` | none: 60 requests/h per IP (header); token: 5,000/h | public REST API | tags, dates, links, release-note lines about kernels, KV cache, quantisation, speculation, parallelism, hardware. Every 6 h |
| GitHub tracked, new and organisation repositories | `api.github.com/search/repositories` | none: 10 searches/min per IP (header) | public REST API | stars, forks, dates, topics; daily star snapshot. 1 to 5 searches per run |
| OpenAI news | `openai.com/news/rss.xml` | none | publisher's RSS | personal use. Every 3 h |
| Google DeepMind, Google Research | `deepmind.google/blog/rss.xml`, `research.google/blog/rss/` | none | publisher's RSS | personal use |
| Meta Engineering (AI research) | `engineering.fb.com/category/ai-research/feed/` | none | publisher's RSS | personal use |
| NVIDIA technical blog | `developer.nvidia.com/blog/feed/` | none | publisher's Atom | personal use |
| Hugging Face, Microsoft Research, PyTorch, vLLM, AMD ROCm, Mistral | see `server/intel/registry.py` | none | publishers' feeds | personal use |
| Simon Willison, Lil'Log, Interconnects, Ahead of AI | same | none | authors' feeds | personal use |
| Hacker News | `hn.algolia.com/api/v1/search_by_date` | none; 10,000 requests/h per IP (widely documented; the official page needs JavaScript) | public API | AI stories with ≥80 points from 3 days. Every 3 h |
| Hacker News: claimed capabilities and failures | `hn.algolia.com/api/v1/search` | same | public API | 25 title searches (`server/intel/adapters/hackernews.py`), 30 days, >20 points; only titles that claim a feat or failure by an AI are kept. Every 12 h |
| Epoch AI benchmarking data | `epoch.ai/data/benchmark_data.zip` | none | **CC BY 4.0** (README in the archive; [terms](https://epoch.ai/benchmarks/use-this-data)). External rows keep their original licence; each result's `attribution` names the original reporter and Epoch AI | scores with a known reporter only, model metadata. Daily |
| Azure Retail Prices | `prices.azure.com/api/retail/prices` | none; [documented unauthenticated API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) | public price list | GPU VM on-demand and spot prices (eastus, eastus2), divided by the GPUs per VM. Daily |

### What is left out of the benchmark import

Humanity's Last Exam, ARC-AGI-2 and other external files without a per-row source are skipped:
whether a company or an independent party reported each score cannot be told. GAIA, WebArena,
MMMU, MathVista, RULER, LongBench, IFEval, LiveCodeBench and MMLU-Pro have definitions but no
importable data here; add scores by hand with their source.

GPU counts per Azure VM size come from Microsoft's VM size pages (for example ND-H100-v5: 8,
ND-GB200-v6: 4, ND-MI300X-v5: 8).

## Needs your credentials (never called without them)

| Source | State | Note |
|---|---|---|
| Reddit (r/LocalLLaMA, r/MachineLearning) | OAuth only, otherwise "not configured" | Reddit [announced](https://ppc.land/reddit-to-halt-public-data-api-access-in-march-2027-as-14-000-apps-register/) on 30 Sep 2026: RSS ended 13 Nov 2026 (feeds answer "Not Found"; our probe got 404), no new API apps after 31 Oct 2026, public Data API access ends March 2027. `robots.txt` disallows everything |
| X recent search | off until you set a token, a rate, the date you checked it and a monthly cap above 0 | official API only; [billed per post returned](https://docs.x.com/x-api/getting-started/pricing), $0.005 on 2026-12-31. See below |
| Fireworks | off | see below |

## X accounts followed and what a refresh costs

The default searches (Settings → X queries, at most 3) are one topic query and the owner's account
list. The 33 handles come from the owner's repository
[prakashdole/Agent-Richard](https://github.com/prakashdole/Agent-Richard), `config/sources.yaml`,
list `x_twitter`, branch `master`. The Instagram list in that file is not used. The handles are in
`server/intel/x_accounts.py`, split into two `(from:a OR from:b …) -is:retweet` queries under 480
characters, each handle once.

- One refresh reads at most queries × 10 posts. With the 3 default searches that is 30 posts:
  `3 × 10 × $0.005 = $0.15`, or at most $4.50 in 30 daily refreshes.
- That maximum is reserved before anything is sent, then settled with the posts X returned.
- The newest post id per query is stored and sent as
  [`since_id`](https://docs.x.com/x-api/posts/search-recent-posts), so later refreshes usually cost
  less. An id older than recent search's 7 days is dropped.
- Nothing is sent while `RICHARD_X_MONTHLY_CAP_USD` is 0 (the default), when the rate is missing or
  its check date is more than 31 days old, or when a refresh could cross the cap. The source then
  reads `not_configured` or `blocked` with the reason.
- The sample workspace holds no X queries and never calls X. The smoke run skips paid sources.
- Only tested with a fake transport. No X request has been made.

## Disabled or not available

| Source | Why |
|---|---|
| OpenReview | The [API docs](https://docs.openreview.net/getting-started/using-the-api) say an account is required; an anonymous `GET /notes` returned 403 `ChallengeRequiredError`. Richard does not solve or bypass challenges. Venue setting kept for later |
| YouTube channel feeds | `youtube.com/robots.txt` disallows `/feeds/videos.xml`. One channel (Yannic Kilcher) is listed but off; enabling it is your decision |
| Anthropic, DeepSeek | no RSS or Atom (`/rss.xml` returned 404). Covered by Hugging Face and GitHub organisations and Hacker News |
| LMSYS | no feed found (404). Covered by SGLang releases and Hacker News |
| Meta AI blog | `ai.meta.com/blog/rss/` returns the HTML site, not a feed. Covered by Meta Engineering and Hugging Face |
| GPU marketplaces (other than Azure) | no keyless, permitted price API used; add prices by hand |
| Instagram | excluded by the owner |

## Fireworks models and prices

Read from [docs.fireworks.ai/serverless/pricing](https://docs.fireworks.ai/serverless/pricing) on
2026-12-31. Standard serverless tier, USD per 1M tokens (input / cached input / output). Model ids
have the form `accounts/fireworks/models/<slug>`.

| Slug | Price |
|---|---|
| `glm-5p3-flash` | 0.15 / 0.03 / 0.50 |
| `nemotron-lightning-3p5-30b-a3b` | 0.05 / 0.01 / 0.20 |
| `deepseek-v4p1-flash-1214` | 0.15 / 0.003 / 0.60 |
| `minimax-m3p1-flash` | 0.15 / 0.015 / 0.60 |
| `glm-5p3` | 1.40 / 0.26 / 4.40 |
| `kimi-k3p2-flash` | 0.30 / 0.006 / 1.20 |

Richard does not use these numbers: you enter the prices and the date you checked them in `.env`.
Structured output uses `response_format: {type: "json_schema"}`
([docs](https://docs.fireworks.ai/structured-responses/structured-response-formatting)). No paid
call was made.

## Smoke run

`uv run python -m server.intel.smoke`, 2026-12-31 about 02:26 IST, throwaway database, no tokens. Paid sources are
always skipped here, because a throwaway database would forget what was spent.

```
source                             status     records  items  devs   secs  detail
amd-rocm                           ok              10     10    10    0.1
deepmind-blog                      ok              19     19    19    6.3
google-research                    ok              16     16    16    0.8
huggingface-blog                   ok              40     40    40    0.4
meta-ai-engineering                ok               5      5     5    0.1
microsoft-research                 ok               5      5     5    1.2
mistral-news                       ok              14     14    14    0.2
nvidia-developer                   ok              40     40    40    0.6
openai-news                        ok              40     40    40    0.3
pytorch-blog                       ok              10     10    10    0.4
vllm-blog                          ok              40     40    40    0.2
epoch-benchmarks                   ok            1588      0     0    1.6  263 models, 1588 scores
ahead-of-ai                        ok               6      6     5    0.3
interconnects                      ok               8      8     8    0.2
lilian-weng                        ok               2      2     2    0.3
simon-willison                     ok              30     30    30    0.2
hf-orgs                            ok              51     51    51    3.7
hf-trending                        ok              28     28    28    0.4
openrouter-models                  ok             899     23    23    2.0  876 prices, 334 models
arxiv                              ok             514    150   150    3.8
hf-daily-papers                    ok              50     50    50    0.6
openreview                         skipped                                 not configured
azure-gpu-prices                   ok              18      0     0    0.4  18 prices
openrouter-endpoints               ok              45      0     0    0.8  45 prices
github-release-flash-attention     ok              13      3     3    0.6  10 releases
github-release-llama-cpp           ok              20     10     1    1.6  10 releases
github-release-lmdeploy            ok              10      0     0    0.6  10 releases
github-release-ollama              ok              11      1     1    0.6  10 releases
github-release-sglang              ok              11      1     1    0.9  10 releases
github-release-tensorrt-llm        ok              12      2     2    0.7  10 releases
github-release-triton              ok               8      0     0    2.9  8 releases
github-release-vllm                ok              11      1     1    0.7  10 releases
github-new                         ok             142     67    67    9.0  75 repos
github-orgs                        ok              26      6     6    1.4  20 repos
github-tracked                     ok               8      0     0    0.6  8 repos
hacker-news                        ok              50     50    49    1.5
hacker-news-capabilities           ok              14     13    13   14.6
reddit                             skipped                                 not configured
x                                  skipped                                 paid source
youtube-yannic-kilcher             skipped                                 off by default

stored: items 741, developments 712, papers 196, models 532, repos 103, releases 78, prices 939, benchmark_results 1571, capabilities 22, alerts 1
0 source(s) failed.
```

The items column counts newly stored items (arXiv keeps 150 of 514).

Development kinds, the same keyless sources before and after the round 2 classification rules:

| Kind | Before (697) | After (712) |
|---|---|---|
| other | 200 | 25 |
| paper | 196 | 196 |
| model_release | 94 | 108 |
| repo | 78 | 88 |
| social | 42 | 76 |
| inference | 58 | 68 |
| technology | 0 | 53 |
| product | 16 | 34 |
| capability | 0 | 22 |
| hardware | 8 | 22 |
| industry | 4 | 12 |
| benchmark | 1 | 8 |

Capability records went from 0 to 22. A paper or model release that claims a capability keeps its
own kind and also gets a record.
