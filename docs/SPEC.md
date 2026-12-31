# Richard product specification (owner's text, 2026-12-30)

This is Prakash's own requirement text, copied verbatim. It replaces the learning, tutoring, Visual Lab and club parts of the Richard Build Kit. Where this file and the kit disagree, this file wins. The kit's privacy, evidence and source-exclusion rules still apply (see `docs/CONTRACT.md`, section "Invariants").

---

Richard will have **exactly two core functions -- Personal Tracking and AI Intelligence.**

Think of it as your personal intelligence dashboard that knows what you're doing, what's happening in the AI industry and the relationship between those two.

# 1. Personal Tracking

## 1.1 Daily activity tracking

- What you worked on today.
- What you researched.
- What you studied.
- What you built.
- What you experimented with.
- Problems you encountered.
- Problems you solved.
- Decisions you made.
- New concepts you came across.
- Things you started but didn't finish.
- Time spent on different activities.
- Productive days and inactive days.
- Daily, weekly and monthly activity history.
- GitHub-style contribution heatmap.

## 1.2 AI conversation tracking

You paste your daily conversations with ChatGPT, Gemini, Claude or any other AI into Richard.

Richard automatically identifies:

- Topics discussed.
- Questions you asked.
- Technical concepts mentioned.
- New concepts introduced to you.
- Concepts you already appeared familiar with.
- Things you repeatedly struggle with.
- Questions you have asked multiple times.
- Potential misunderstandings.
- Research you conducted.
- Decisions you took.
- Projects discussed.
- Ideas worth remembering.
- Unanswered questions.
- Tasks you delegated to AI.
- Things you independently figured out.
- Things you accepted without questioning.
- Follow-up work remaining.

It should support:

- Raw conversation pasting.
- Multiple conversations at once.
- Chat export files.
- Automatic categorisation.
- Duplicate detection.
- Full-text search.
- Conversation history.
- Filtering by model, subject and date.
- Editing incorrectly identified information.

## 1.3 Knowledge tracking

A detailed record of your technical knowledge across different domains.

| Domain | Things tracked |
|---|---|
| Mathematics | Algebra, calculus, probability, statistics, linear algebra, optimisation |
| Machine learning | Regression, classification, clustering, evaluation |
| Deep learning | Neural networks, backpropagation, optimisers |
| LLMs | Attention, tokenisation, embeddings, transformers |
| Architectures | MoE, SSMs, JEPA, diffusion, world models |
| AI training | Pretraining, SFT, RLHF, RLVR |
| Inference | Batching, speculative decoding, quantisation |
| GPU computing | CUDA, memory bandwidth, kernels, GPU architecture |
| Distributed computing | Tensor, pipeline and expert parallelism |
| AI agents | MCP, tools, memory, orchestration |
| Multimodal AI | Vision, audio, video, speech |
| Research | Papers, experiments, evaluation methodologies |
| Engineering | APIs, databases, infrastructure, deployment |
| Business | AI economics, pricing, competition, unit economics |

Each individual concept can have a status.

| Status | Meaning |
|---|---|
| Unexplored | No recorded interaction |
| Encountered | Came across the concept |
| Explored | Researched or discussed it |
| Understood | You report understanding it or have supporting evidence |
| Applied | Used it in practical work |
| Implemented | Built something using it |
| Verified | Demonstrated understanding through recorded work |
| Needs attention | Repeated confusion or unresolved questions |

Richard should distinguish **self-reported knowledge, inferred familiarity and demonstrated knowledge**.

No compulsory quizzes or examinations.

## 1.4 Personal knowledge gaps

- Subjects you frequently encounter but don't understand.
- Missing mathematical foundations.
- Missing prerequisites.
- Advanced concepts you're using without understanding their fundamentals.
- Areas where your knowledge appears shallow.
- Areas where you're technically strong.
- Topics you haven't explored in months.
- Concepts you're repeatedly asking AI about.
- Important industry concepts you've never encountered.
- Differences between your practical and theoretical knowledge.

For example:

> You've discussed speculative decoding 14 times and deployed it twice. However, there's no recorded evidence that you've explored its acceptance algorithm.

That's it. Richard points out the gap. It doesn't start teaching you.

## 1.5 AI dependency tracking

This is particularly important for your original problem.

- How frequently you use AI.
- Which AI models you use.
- What you use each model for.
- Research delegated to AI.
- Planning delegated to AI.
- Coding delegated to AI.
- Debugging delegated to AI.
- Decisions made independently.
- AI suggestions you questioned.
- AI suggestions you verified.
- AI suggestions you directly accepted.
- Prompts transferred between models.
- Projects where AI handled most of the technical work.
- Changes in your independent contribution over time.

These would be estimates based on available conversation evidence, with the ability to correct them.

## 1.6 Project tracking

- Active projects.
- Completed projects.
- Abandoned projects.
- Project ideas.
- Current development stage.
- Technologies used.
- GitHub repositories.
- Recent commits.
- Technical decisions.
- Problems encountered.
- Pending decisions.
- Experiments conducted.
- Concepts encountered through each project.
- Last activity.
- AI contribution.
- Your contribution.
- Project history.

## 1.7 Personal experiment tracking

Especially useful considering your GPU experiments.

- Model name and version.
- GPU used.
- GPU memory.
- Inference engine.
- Quantisation.
- Context length.
- Concurrent users.
- Prefill speed.
- Decode speed.
- Aggregate throughput.
- TTFT.
- Memory consumption.
- Speculative decoding configuration.
- Hourly infrastructure cost.
- Cost per million tokens.
- Configuration files.
- Results.
- Failed experiments.
- Personal best results.
- Comparison with previous experiments.

## 1.8 Personal resource library

- Saved research papers.
- Saved Tweets.
- Saved Reddit posts.
- Saved GitHub repositories.
- Saved articles.
- Saved videos.
- Courses you're following.
- Books.
- Personal notes.
- Important conversations.
- Interesting ideas.
- Bookmarks.
- Reading history.
- Read and unread status.
- Personal annotations.
- Automatic tagging.

## 1.9 Personal analytics

- Most researched topics.
- Most frequently discussed technologies.
- Most used AI models.
- Most common questions.
- Most active projects.
- Strongest technical domains.
- Least explored domains.
- Knowledge growth by domain.
- Weekly and monthly comparisons.
- Changing interests.
- Research consistency.
- Practical work versus theoretical exploration.
- AI-assisted versus independently recorded work.
- Percentage of your selected curriculum covered.
- Personal milestones.

---

# 2. AI Intelligence

This is the part responsible for keeping you updated with everything important happening in AI.

## 2.1 New model releases

Automatically track:

- New proprietary models.
- New open-weight models.
- New reasoning models.
- Coding models.
- Small language models.
- Multimodal models.
- Image generation models.
- Video generation models.
- Speech and audio models.
- Embedding models.
- Rerankers.
- World models.
- Robotics models.
- Experimental research models.

For every model, Richard should collect the following where publicly available.

| Category | Information |
|---|---|
| Identity | Name, developer, release date, version |
| Architecture | Dense, MoE, hybrid or other |
| Parameters | Total and active parameters |
| Context | Maximum input and output tokens |
| Capabilities | Text, vision, audio, tools, reasoning |
| Performance | Benchmarks and independent evaluations |
| Speed | TPS, TTFT, latency |
| Pricing | Input, output, caching and batch pricing |
| Deployment | VRAM requirements, supported engines |
| Availability | API, downloadable weights, licence |
| Improvements | Changes from previous generation |
| Limitations | Known weaknesses and restrictions |

## 2.2 Extraordinary AI capabilities

This deserves its own dedicated feed.

The kind of things you originally mentioned.

- Solving previously unsolved mathematical problems.
- Scientific discoveries.
- Reconstructing shredded documents.
- Lip-reading demonstrations.
- Physical event prediction.
- Advanced visual reasoning.
- Autonomous software engineering.
- Long-running autonomous agents.
- Discovering new algorithms.
- Complex video understanding.
- Robotics breakthroughs.
- Real-world autonomous task completion.
- Unexpected model behaviours.
- Previously undocumented capabilities.
- Failure cases exposing model limitations.

Every capability should include:

- Original demonstration.
- Model used.
- Who discovered it.
- Date discovered.
- What exactly happened.
- Experimental conditions.
- Whether others reproduced it.
- Whether previous models could do it.
- Limitations.
- Credibility.

## 2.3 Research paper intelligence

- Newly published papers.
- Trending papers.
- Highly discussed papers.
- Papers from important research labs.
- Breakthrough research.
- Papers challenging existing assumptions.
- New architectures.
- Training methodologies.
- Inference optimisation.
- Mathematical discoveries.
- New datasets.
- New benchmarks.
- Negative research results.
- Failed replication attempts.
- Papers with released code.
- Papers with available model weights.
- Papers connected to your interests.

Each paper gets a short intelligence report containing what changed, the main finding, evidence, limitations, significance and original links.

## 2.4 Emerging technology radar

Track concepts from the moment they start gaining attention.

For example:

- JEPA.
- World models.
- Diffusion language models.
- State-space models.
- Test-time training.
- Recursive architectures.
- Continuous learning.
- Long-term agent memory.
- Alternative attention mechanisms.
- Neural architecture innovations.
- New quantisation techniques.
- Speculative decoding methods.
- New reinforcement learning methods.
- Computer-use agents.
- Autonomous research agents.

For every emerging technology, track:

- When it first appeared.
- Growth in research activity.
- Growth in industry discussion.
- Organisations working on it.
- Related papers.
- Related repositories.
- Commercial adoption.
- Whether interest is increasing or declining.
- Whether published evidence supports the hype.

## 2.5 Model benchmark tracker

A constantly updated model comparison database.

| Category | Examples |
|---|---|
| Coding | SWE-bench, LiveCodeBench, Terminal-Bench |
| Mathematics | AIME, FrontierMath |
| Reasoning | GPQA, HLE, ARC-AGI |
| General knowledge | MMLU, MMLU-Pro |
| Agents | GAIA, WebArena |
| Vision | MMMU, MathVista |
| Long context | RULER, LongBench |
| Instruction following | IFEval |
| Human preference | Arena evaluations |
| Efficiency | Speed, latency, token consumption and cost |

Additional features:

- Compare multiple models.
- Compare model generations.
- Historical benchmark graphs.
- Performance per dollar.
- Performance per second.
- Open-weight versus proprietary performance.
- Reasoning enabled versus disabled.
- Benchmark contamination warnings.
- Independent versus company-reported scores.
- Benchmark configuration differences.
- Missing and incomparable results clearly marked.

## 2.6 GPU and inference intelligence

Considering your interests, this should receive particularly high priority.

- New NVIDIA GPUs.
- AMD accelerators.
- TPUs.
- Custom AI accelerators.
- New GPU architectures.
- HBM developments.
- CUDA updates.
- New inference engines.
- vLLM updates.
- SGLang updates.
- llama.cpp updates.
- TensorRT-LLM updates.
- FlashAttention developments.
- New CUDA kernels.
- Quantisation developments.
- KV cache optimisation.
- Speculative decoding developments.
- Distributed inference.
- Model-specific inference benchmarks.
- Cloud GPU pricing.
- Spot GPU availability where accessible.
- Cost per token improvements.
- New hardware compatibility.
- Real-world deployment reports.

## 2.7 GitHub intelligence

- Trending AI repositories.
- Fastest-growing repositories.
- Newly released frameworks.
- Important repository releases.
- Major commits.
- New inference libraries.
- Open-source alternatives to paid products.
- New developer tools.
- MCP servers.
- Agent skills.
- New SDKs.
- Experimental projects.
- Research implementations.
- Interesting forks.
- Repositories losing maintenance activity.
- Repositories related to your existing projects.

## 2.8 AI products and developer tools

- New AI applications.
- Coding agents.
- AI IDEs.
- Browser agents.
- Research tools.
- Automation platforms.
- API providers.
- New subscription plans.
- Pricing changes.
- Free-tier changes.
- Usage-limit changes.
- Newly available features.
- Product shutdowns.
- Model deprecations.
- Product comparisons.
- New integrations.

## 2.9 AI industry and business intelligence

Important for your CEO and CTO responsibilities.

- AI startup launches.
- Funding rounds.
- Acquisitions.
- Company valuations.
- Partnerships.
- Major hiring announcements.
- Researcher movements.
- New AI companies.
- Product launches.
- Industry competition.
- Cloud infrastructure developments.
- AI regulations.
- Open-source licensing changes.
- AI infrastructure economics.
- New business opportunities.
- Startup accelerator programmes.
- GPU and API credit programmes.
- Grants and funding opportunities.

## 2.10 Pricing intelligence

- Model API price changes.
- Cheapest providers for a model.
- Input and output token pricing.
- Prompt caching discounts.
- Batch inference discounts.
- GPU rental prices.
- Serverless inference costs.
- Subscription pricing changes.
- Free available credits.
- Provider-specific offers.
- Historical pricing.
- Price-drop notifications.
- Estimated self-hosting versus API costs.

## 2.11 Social intelligence

Monitor discussions across:

- X / Twitter.
- Reddit.
- Hacker News.
- GitHub.
- Hugging Face.
- AI research blogs.
- Company announcements.
- Researcher blogs.
- arXiv.
- OpenReview.
- YouTube, where relevant.

Track:

- What researchers are discussing.
- What developers are discovering.
- What people are actually building.
- Viral AI demonstrations.
- Community experiments.
- Real-world model performance.
- Controversies.
- Criticism.
- Reported limitations.
- Rumours and leaks, clearly labelled.
- Community sentiment.
- Emerging discussion topics.

No Instagram.

## 2.12 Company and researcher watchlists

Personally follow organisations such as OpenAI, Anthropic, Google DeepMind, Meta, NVIDIA, DeepSeek, Mistral and other companies of your choice.

For each watchlist:

- Latest announcements.
- Released models.
- Published papers.
- GitHub activity.
- Product changes.
- Pricing changes.
- Important employee announcements.
- Research directions.
- Historical timeline.
- Custom notifications.

---

# 3. Where personal tracking and AI intelligence connect

This is what makes Richard valuable beyond a normal AI news aggregator.

## 3.1 What you missed

Richard compares industry developments with your recorded activity.

For example, an illustrative weekly report could look like this.

| Development | Your status |
|---|---|
| New inference optimisation | Already explored |
| New reasoning model | Aware, haven't investigated |
| JEPA research development | Unexplored |
| New quantisation method | Partially explored |
| API price reduction | Missed |
| New GPU architecture | Already researched |

## 3.2 Personalised intelligence

Richard should automatically identify:

- Developments directly affecting your projects.
- New models that could replace models you're using.
- Better alternatives to your current infrastructure.
- Cheaper alternatives to your current APIs.
- New techniques related to problems you've encountered.
- Research relevant to your previous experiments.
- Solutions to previously unresolved questions.
- Developments affecting your startup.
- Important developments outside your usual interests.

## 3.3 Personal knowledge freshness

Richard should track whether information you've previously encountered has become outdated.

Examples:

> A model you previously evaluated has received a major update.

> An inference limitation you encountered has reportedly been fixed upstream.

> A technique you researched three months ago now has a substantially faster implementation.

> An API provider you previously considered expensive has reduced its pricing.

## 3.4 Importance ranking

Every development gets evaluated independently across these factors.

| Factor | What it measures |
|---|---|
| Global importance | Potential impact on the AI industry |
| Personal relevance | Connection to your interests |
| Novelty | How genuinely new it is |
| Credibility | Quality of supporting evidence |
| Practical usefulness | Whether you could use it |
| Technical significance | Depth of improvement |
| Business relevance | Impact on your startup |
| Urgency | Whether it requires immediate attention |

You should be able to distinguish between something globally important and something personally important.

---

# 4. Common dashboard functionality

These are supporting features across both sections.

- Universal search.
- Date-range selection.
- Topic filters.
- Source filters.
- Company filters.
- Model filters.
- Sort by importance.
- Sort by newest.
- Sort by relevance.
- Save and bookmark.
- Mark as seen.
- Mark as explored.
- Hide irrelevant content.
- Mute sources.
- Follow topics.
- Personal notes.
- Custom watchlists.
- Duplicate removal.
- Related developments.
- Source verification.
- Historical timelines.
- Daily briefing.
- Weekly briefing.
- Monthly summary.
- Breaking development alerts.
- Data export.
- Data deletion.
- API usage tracking.
- API spending limits.
- Source connection status.
- Last successful refresh.
- Automatic background updates.

# 5. What the main dashboard should immediately show

When you open Richard, you should immediately see:

1. **What's happened in AI since you last opened Richard.**
2. **The most important developments today.**
3. **New models and extraordinary capabilities.**
4. **Trending research and technologies.**
5. **Developments relevant to your work.**
6. **Your recent activity.**
7. **Your personal progress.**
8. **Important things you have missed.**
9. **Changes affecting your existing projects.**
10. **Your current watchlist.**

Everything else should be accessible through clicking, expanding, searching or filtering. We don't need twenty navigation items to accommodate these features.

---

# 6. Things we're completely removing

- AI tutor.
- Teaching agents.
- OpenMAIC integration.
- Sahaya integration.
- Manim generation.
- Anatomy generation.
- Visual Lab.
- Classroom mode.
- Quizzes.
- Examinations.
- Flashcards.
- Spaced repetition sessions.
- Compulsory daily schedules.
- Lesson generation.
- Study timers.
- Gamification.
- Motivational messages.
- Artificial intelligence scores.
- Unnecessary greetings.
- Decorative animations.

You can continue learning through ChatGPT, Gemini, courses, research papers and practical experimentation independently.

**Richard's responsibility ends at collecting, organising, tracking, analysing and informing you.**

---

## Owner's delivery notes from the same message

- The earlier dashboard is rejected. Scrap the whole UI and build a new one. It should be minimalistic but include everything above. Full creative freedom.
- Use Frontend Inspo MCP (`npx -y frontend-inspo-mcp`) for components, animations, dashboard and UI references.
- The lead orchestrates and does not write the product code. Up to three sub-agents on Claude Sonnet 5.6, reasoning effort xhigh, auto-compact at 30%.
- From the original request, still in force: keyless public feeds and manual links work without credentials; X and Reddit only through permitted access; no Instagram anywhere; Fireworks only through explicit configuration with verified model IDs and costs; a sample workspace kept separate from personal statistics; no publishing, pushing, spending or messaging without authorisation; run the app, lint, type checks, unit, integration and browser tests; inspect desktop and phone screenshots; restart and verify persistence; test the no-key path.
