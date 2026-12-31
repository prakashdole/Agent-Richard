# Grouping, classification, evidence and ranking

Every rule here is deterministic. The code is `server/intel/group.py`, `classify.py`, `rank.py`,
`technologies.py` and `bench.py`; the tests are in `tests/intel/`.

## 1. Grouping items into developments

Strong signals merge automatically. Two items are the same development when they share any of:

| Key | Example |
|---|---|
| canonical link (trackers removed, `https` only) | a company post and the Hacker News thread linking it |
| arXiv id | the arXiv feed and Hugging Face daily papers |
| repository release tag | `vllm-project/vllm@v0.19.0` |
| repository root | a repo item and a post linking it |
| hub model id | `huggingface.co/Org/Model` and a listing that names it |
| normalised model name (model items only) | "Kimi K3.2 Flash" and `Kimi-K3.2-Flash` |

Title similarity merges are **suggested**, not certain: only posts, announcements and manual
links, within 4 days, with Jaccard similarity of title words ≥ 0.6, at least 3 shared words and
identical version numbers. The same posts also match when both claim a solved or disproved result
with the same name ("Poincaré conjecture"; "Birch and Swinnerton-Dyer" or "BSD"), within 10 days,
unless they name different labs. They are marked `suggested` and can be split. Merge, split and undo are
owner actions; a split item stays apart on later fetches.

Each item has a role: `origin` (the most authoritative page: the author's own channel beats
coverage and posts), `repost`, `coverage`, `update`, `replication`, `disagreement`.
`independent_source_count` counts different speakers other than the origin, excluding reposts.
A post's speaker is its poster, not the page it links to.

## 2. Classification

`kind` comes from the item type first (paper, model, release, repository), then from keyword
rules on the title and first 240 characters, in this order: funding, acquisition or regulation →
industry; inference engine names → inference; a release verb with a model name → model release;
a specific capability pattern → capability; price words → pricing; hardware words → hardware;
inference words → inference; other industry words → industry; benchmark words → benchmark;
a repository link → repo; product words → product; otherwise social (for posts) or other.

A company or researcher post that none of these rules match gets, in order: model release (a model
family and version in the title, or "weights are now open"), repository (a version number),
inference or hardware (GPU and serving words), benchmark, social commentary (researcher blogs),
product (customer stories), the publisher's own category (research, product, company …), industry,
and finally technology when it uses technical AI words. Only the rest stays "other".

Social posts add labels (`rumour`, `leak`, `controversy`, `criticism`, `limitation`,
`community_experiment`, `viral_demo`, `real_world_performance`). Sentiment is a small word list
and is only an estimate.

## 2a. Capability claims (SPEC §2.2)

`server/intel/capability.py`. A claim needs **an AI actor and a claimed feat or failure together**:
"Beal's Conjecture has been solved by OpenAI", "Claude still falls for old jailbreak exploits".
A link to an AI lab's own page also supplies the actor. Questions (also with a subtitle after the
"?"), how-tos, opinions and company affairs (policy, privacy, lawsuits, patents) are never claims,
and a claim cannot run across a sentence end.

Categories: maths solved, document reconstruction, lip reading, algorithm discovery, scientific
discovery, physical prediction, visual reasoning, video understanding, robotics, autonomous software,
long-running agent, real-world task, unexpected behaviour, failure case, new capability.

- Titles are checked against every category.
- A lab post's summary is checked sentence by sentence for concrete feats (not "first" or "fails",
  which launch posts use loosely).
- A paper's abstract counts only for maths, algorithms, document reconstruction and lip reading, and
  only when the AI is what did it.
- Model cards, releases and repositories are never claims.

Candidates come from every source plus Hacker News title searches over 30 days (20 points or more).
A record's evidence is **demo only** until a linked source reproduces or disputes it. Reproduction
and previous models are "unknown" unless a source says otherwise; "who discovered it" is filled only
from "How <name> used …", the channel owner, the paper's authors or "by <lab>" in the title. The
model is the one said to have done it: "built a Kimi-K3 kernel" names what was worked on.
"What happened" is a source's own sentence only when it says more than the headline; otherwise it is
empty.

## 3. Evidence class

| Class | Rule |
|---|---|
| `disputed` | a linked item reports a failed reproduction, retraction or misleading claim |
| `independent_test` | a different speaker says they reproduced or tested it **and** states conditions (hardware, batch size, prompt count …) |
| `rumour` | the title reports something unreleased or unconfirmed |
| `author_report` | a paper, model card, release, repository, company feed or official domain |
| `demo_only` | a demo, video or clip with no method, code, paper or evaluation; every capability claim not yet reproduced or disputed |
| `unverified` | everything else |

Reposts never raise evidence. Claims keep the narrowest sentence from the primary source (one with
a number when there is one), the hardware and software it mentions, and a list of what it does not
say (hardware, comparison baseline, independent reproduction). `scope` stays empty unless known.

## 4. The eight factors

Each factor is 0 to 1 with plain reasons. Values are rounded to 2 decimals for display only;
scores are computed from the raw values and rounded once.

| Factor | Rule |
|---|---|
| global_importance | base by kind (model release .45, capability .40, industry .35, hardware .35, pricing .30, inference .30, product .25, benchmark .25, technology .20, paper .15, repo .15, social .15, other .10) + .1 per independent source (max .3) + popularity (.12 or .25: HN 100/300 points, HF 10/50 upvotes, 500/2000 stars, 100/500 likes) + major lab on its own channel (.25 for model, product, hardware, pricing; .1 otherwise) |
| personal_relevance | strongest link in full plus half of the others: a model you use .55; concept you work on up to .60; project technology .45; experiment engine or model .35; experiment GPU, a provider you use, a followed topic, an open question, a recorded problem .30; an interest .20; a watched company .10 |
| novelty | .8 within 3 days, .55 within 14, else .25; ×.6 for an update or a discussion; +.2 for a stated first or new method |
| credibility | independent_test .90 (+.05 per extra reproduction, max .1), author_report .70, demo_only .35, unverified .35, disputed .20, rumour .10 |
| practical_usefulness | rumour .05; software release .80; open weights .75; released code .70; repo .65; product or price .60; model or inference .55; capability .35; hardware, paper, social .30; industry .15 |
| technical_significance | base by kind (capability .65 … industry .10) + .15 per deep topic (kernel, KV cache, speculative decoding, quantisation, distributed inference, new architecture, maths), max +.30 |
| business_relevance | industry or pricing .65, product or model .40, hardware .30, else .10; +.35 for your startup focus |
| urgency | .5 within a day, .3 within 3, else .1; +.4 for a removal, deprecation or licence change; +.3 if it names a model or provider you use; rumour .1 |

Personal relevance is a pure function of the development and the interest profile (Worker C's
`interest_profile` plus followed topics, interests, used models and providers, watched companies
and startup focus from Settings).

**Popularity can raise global importance; it never changes credibility.**

## 5. Scores, levels and ordering

Default weights (editable in Settings, 0 to 1 each): global_importance .80, personal_relevance
1.00, novelty .10, credibility .20, practical_usefulness .15, technical_significance .15,
business_relevance .05, urgency .05.

- `global_score` = weighted mean of every factor **except** personal relevance, × 100.
- `personal_score` = weighted mean of every factor **except** global importance, × 100.
- Level: high ≥ 65, medium ≥ 40, else low. Personal level is low when relevance < .2.
- `watch_only`: credibility < 0.5. Today lists these separately; they raise no watchlist alerts.
- `is_breaking`: global score ≥ 70, at most 36 hours old, not watch-only.
- `top_reasons`: the strongest personal reason (if any) and the strongest global one.
- Today and briefings order by the briefing weights (default half global, half personal).

## 6. Other rules

- **Technology trend**: the last 4 weeks against the 4 before. `insufficient_data` unless there
  are at least 6 signals and something older than 4 weeks. Rising > 1.5×, declining < 0.67×.
- **Evidence versus hype**: unknown under 3 items; supported with ≥ 3 papers or independent tests
  and discussions ≤ 4× those; unsupported with no paper or test and ≥ 5 discussions; else mixed.
- **Repository maintenance**: active (pushed within 30 days), slowing (within 180), stale, archived.
- **Comparison**: one result per model, preferring a configuration all models share (independent
  first). Rows are comparable only when every stated configuration field and the reporter match.
  Differences in points and relative change are separate derived rows with formulas. Score per
  dollar uses (3 × input + output) ÷ 4.
- **Alerts** (only for things 3 days old or newer, each once): breaking, watchlist, a model you
  use is mentioned, a price drop on a used or watched model, a source failing 3 times in a row.
- **arXiv selection**: about 900 papers a day arrive. Richard keeps those touching followed
  topics, the SPEC §2.4 technologies or your interests, at most 150 per fetch.
- **Since you last opened**: developments first seen after the previous visit and at most 3 days
  older than it. On a first visit it covers the same window as Today (36 hours, or 3 days on a quiet
  day). `/visit` calls within 5 minutes count as the same visit. Today's counts,
  `/intel/developments?new_since_visit=1` and `is_new_since_visit` all use this one rule.
