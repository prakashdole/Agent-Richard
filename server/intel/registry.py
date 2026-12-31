"""Built-in companies, benchmark definitions, sources and emerging technologies.

Every source URL here was checked on 2026-12-31 (docs/sources.md records the result).
"""

import sqlite3

from server import config, settings_store
from server.intel.adapters import (
    arxiv,
    azure,
    epoch,
    feeds,
    github,
    hackernews,
    huggingface,
    openrouter,
    reddit,
    x,
)

# id, name, kind, url, github_org, hf_org, aliases ("=Meta" matches that exact capitalisation), watched
COMPANIES = [
    ("openai", "OpenAI", "lab", "https://openai.com", "openai", "openai",
     ["OpenAI", "ChatGPT", "GPT-5", "GPT-6", "Codex"], 1),
    ("anthropic", "Anthropic", "lab", "https://www.anthropic.com", "anthropics", None,
     ["Anthropic", "Claude"], 1),
    ("google-deepmind", "Google DeepMind", "lab", "https://deepmind.google", "google-deepmind", "google",
     ["Google DeepMind", "DeepMind", "Gemini", "Gemma", "Google Research", "Google"], 1),
    ("meta", "Meta", "lab", "https://ai.meta.com", "facebookresearch", "facebook",
     ["=Meta", "Meta AI", "Llama", "meta-llama"], 1),
    ("nvidia", "NVIDIA", "company", "https://www.nvidia.com", "NVIDIA", "nvidia",
     ["NVIDIA", "Nemotron"], 1),
    ("deepseek", "DeepSeek", "lab", "https://www.deepseek.com", "deepseek-ai", "deepseek-ai",
     ["DeepSeek"], 1),
    ("mistral", "Mistral", "lab", "https://mistral.ai", "mistralai", "mistralai",
     ["Mistral", "Mixtral", "Codestral", "Magistral"], 1),
    ("qwen", "Qwen (Alibaba)", "lab", "https://qwen.ai", "QwenLM", "Qwen",
     ["Qwen", "Alibaba", "Tongyi"], 1),
    ("microsoft", "Microsoft", "company", "https://www.microsoft.com/research", "microsoft", "microsoft",
     ["Microsoft"], 1),
    ("xai", "xAI", "lab", "https://x.ai", "xai-org", "xai-org", ["xAI", "Grok"], 1),
    ("amd", "AMD", "company", "https://www.amd.com", "ROCm", "amd", ["AMD", "ROCm"], 1),
    ("huggingface", "Hugging Face", "company", "https://huggingface.co", "huggingface", "HuggingFaceTB",
     ["Hugging Face", "HuggingFace"], 1),
    ("moonshot", "Moonshot AI", "lab", "https://www.moonshot.ai", "MoonshotAI", "moonshotai",
     ["Moonshot", "Kimi"], 0),
    ("zhipu", "Z.ai (Zhipu)", "lab", "https://z.ai", "zai-org", "zai-org",
     ["Zhipu", "Z.ai", "=GLM"], 0),
    ("minimax", "MiniMax", "lab", "https://www.minimax.io", "MiniMax-AI", "MiniMaxAI", ["MiniMax"], 0),
]  # fmt: skip
# Extra model-hub organisations that belong to a company ("meta-models" is verified as Meta Inc.).
EXTRA_HF_ORGS = {"meta": ["meta-llama", "meta-models"]}
# Organisation slugs used by hubs and listings, mapped to company ids.
ORG_SLUGS = {
    "openai": "openai",
    "anthropic": "anthropic",
    "google": "google-deepmind",
    "google-deepmind": "google-deepmind",
    "meta-llama": "meta",
    "meta-models": "meta",
    "facebook": "meta",
    "facebookresearch": "meta",
    "nvidia": "nvidia",
    "deepseek": "deepseek",
    "deepseek-ai": "deepseek",
    "mistralai": "mistral",
    "qwen": "qwen",
    "qwenlm": "qwen",
    "microsoft": "microsoft",
    "x-ai": "xai",
    "xai-org": "xai",
    "amd": "amd",
    "rocm": "amd",
    "huggingface": "huggingface",
    "huggingfacetb": "huggingface",
    "anthropics": "anthropic",
    "moonshotai": "moonshot",
    "z-ai": "zhipu",
    "zai-org": "zhipu",
    "minimax": "minimax",
    "minimaxai": "minimax",
    "minimax-ai": "minimax",
}

# Established model developers beyond the followed companies, as hubs, listings and Epoch name
# them. A model from anyone not here, not a company and not in Epoch's data is a community upload.
OTHER_DEVELOPER_LIST = """
    tencent, tencentarc, tencent-hunyuan, baidu, bytedance, bytedance-seed, bytedance-research, inclusionai,
    ant group, openbmb, stepfun, stepfun-ai, 01-ai, 01.ai, baichuan, baichuan-inc, internlm, opengvlab,
    shanghai ai lab, allenai, ai2, allen institute for ai, cohere, coherelabs, cohereforai, cohere labs,
    ai21, ai21labs, ai21 labs, ibm, ibm-granite, apple, amazon, amazon-science, stability, stabilityai,
    stability ai, black-forest-labs, black forest labs, liquidai, liquid ai, reka, rekaai, reka ai,
    databricks, snowflake, salesforce, writer, upstage, lgai-exaone, lg ai research, samsung, sarvam,
    sarvamai, tiiuae, technology innovation institute, naver, naver-hyperclovax, nousresearch,
    nous research, perplexity, perplexity-ai, thinkingmachines, thinking machines, thinking machines lab,
    poolside, inception, inceptionlabs, kyutai, xiaomi, xiaomimimo, meituan, meituan-longcat, kwaipilot,
    kuaishou, sensetime, huawei, skywork, rednote-hilab, primeintellect, prime intellect, arcee-ai,
    arcee ai, servicenow, servicenow-ai, adobe, intel, sony, shopify, cursor, cognition, inflection,
    aleph alpha, aleph-alpha, voyageai, voyage ai, jinaai, jina ai, mixedbread-ai, nomic-ai, nomic ai,
    baai, thudm, alibaba-nlp, wan-ai
    """
OTHER_DEVELOPERS = frozenset(name.strip() for name in OTHER_DEVELOPER_LIST.split(","))

PUBLIC_SET = "The questions are public, so training-data contamination is possible."
# id, name, category, unit, higher_is_better, url, contamination note
BENCHMARKS = [
    ("swe-bench", "SWE-bench", "coding", "%", 1, "https://www.swebench.com",
     "Tasks come from public repositories; training-data contamination is possible."),
    ("livecodebench", "LiveCodeBench", "coding", "%", 1, "https://livecodebench.github.io",
     "Uses newly published problems; compare only results over the same release window."),
    ("terminal-bench", "Terminal-Bench", "coding", "%", 1, "https://www.tbench.ai",
     "Scores depend heavily on the agent harness around the model."),
    ("aider-polyglot", "Aider polyglot", "coding", "%", 1, "https://aider.chat/docs/leaderboards/",
     PUBLIC_SET),
    ("aime", "AIME", "math", "%", 1, "https://epoch.ai/benchmarks/otis-mock-aime-2024-2025",
     "Competition problems and solutions are public; contamination is likely for older sets."),
    ("frontiermath", "FrontierMath (tiers 1-3)", "math", "%", 1, "https://epoch.ai/frontiermath",
     "The problem set is mostly private."),
    ("frontiermath-tier-4", "FrontierMath (tier 4)", "math", "%", 1, "https://epoch.ai/frontiermath",
     "The problem set is mostly private."),
    ("gpqa", "GPQA", "reasoning", "%", 1, "https://arxiv.org/abs/2311.12022", PUBLIC_SET),
    ("hle", "Humanity's Last Exam", "reasoning", "%", 1, "https://lastexam.ai",
     "Part of the set is private; public questions can leak into training data."),
    ("arc-agi", "ARC-AGI", "reasoning", "%", 1, "https://arcprize.org",
     "Compare the same ARC-AGI version and evaluation set only."),
    ("mmlu", "MMLU", "knowledge", "%", 1, "https://arxiv.org/abs/2009.03300",
     "Public and widely reproduced online; contamination is likely."),
    ("mmlu-pro", "MMLU-Pro", "knowledge", "%", 1, "https://arxiv.org/abs/2406.01574", PUBLIC_SET),
    ("simpleqa", "SimpleQA Verified", "knowledge", "%", 1, "https://epoch.ai/benchmarks", PUBLIC_SET),
    ("gaia", "GAIA", "agents", "%", 1, "https://huggingface.co/gaia-benchmark", PUBLIC_SET),
    ("webarena", "WebArena", "agents", "%", 1, "https://webarena.dev",
     "Depends on the agent harness and the environment version."),
    ("mmmu", "MMMU", "vision", "%", 1, "https://mmmu-benchmark.github.io", PUBLIC_SET),
    ("mathvista", "MathVista", "vision", "%", 1, "https://mathvista.github.io", PUBLIC_SET),
    ("ruler", "RULER", "long_context", "%", 1, "https://github.com/NVIDIA/RULER",
     "Synthetic tasks; compare only at the same context length."),
    ("longbench", "LongBench", "long_context", "%", 1, "https://github.com/THUDM/LongBench", PUBLIC_SET),
    ("ifeval", "IFEval", "instruction", "%", 1, "https://arxiv.org/abs/2311.07911", PUBLIC_SET),
    ("arena", "Arena", "preference", "Elo", 1, "https://arena.ai/leaderboard",
     "Human preference votes; style affects ratings."),
    ("speed", "Output speed", "efficiency", "tokens/s", 1, None,
     "Depends on provider, hardware and load."),
    ("latency", "Time to first token", "efficiency", "ms", 0, None,
     "Depends on provider, region and load."),
    ("tokens-per-task", "Tokens per task", "efficiency", "tokens", 0, None,
     "Depends on the harness and reasoning settings."),
    ("cost-per-task", "Cost per task", "efficiency", "USD", 0, None,
     "Depends on prices on the day of the run."),
]  # fmt: skip

# SPEC §2.4: id (and taxonomy slug), name, aliases
TECHNOLOGIES = [
    ("jepa", "JEPA", ["JEPA", "joint embedding predictive"]),
    ("world-models", "World models", ["world model", "world models"]),
    ("diffusion-language-models", "Diffusion language models", ["diffusion language model", "diffusion LLM"]),
    ("state-space-models", "State-space models", ["state space model", "state-space model", "Mamba"]),
    ("test-time-training", "Test-time training", ["test-time training", "test time training"]),
    ("recursive-architectures", "Recursive architectures", ["recursive architecture", "recursive model"]),
    ("continual-learning", "Continual learning", ["continual learning", "continuous learning"]),
    ("agent-memory", "Long-term agent memory", ["agent memory", "long-term memory"]),
    ("alternative-attention", "Alternative attention mechanisms",
     ["linear attention", "sparse attention", "attention alternative"]),
    ("neural-architecture-innovation", "Neural architecture innovations",
     ["new architecture", "novel architecture"]),
    ("new-quantisation-methods", "New quantisation techniques", ["quantization", "quantisation", "NVFP4"]),
    ("speculative-decoding", "Speculative decoding", ["speculative decoding", "EAGLE-3", "draft model"]),
    ("new-rl-methods", "New reinforcement learning methods", ["reinforcement learning", "RLVR", "GRPO"]),
    ("computer-use-agents", "Computer-use agents", ["computer use", "computer-use"]),
    ("autonomous-research-agents", "Autonomous research agents", ["research agent", "AI scientist"]),
]  # fmt: skip

TRACKED_REPOS = [
    "vllm-project/vllm",
    "sgl-project/sglang",
    "ggml-org/llama.cpp",
    "NVIDIA/TensorRT-LLM",
    "Dao-AILab/flash-attention",
    "ollama/ollama",
    "triton-lang/triton",
    "InternLM/lmdeploy",
]
# Very frequent releasers: only releases whose notes mention inference highlights become developments.
HIGHLIGHT_ONLY = {"ggml-org/llama.cpp", "ollama/ollama"}

FETCHERS = {
    "arxiv": arxiv.fetch,
    "feed": feeds.fetch,
    "hf_daily": huggingface.fetch_daily_papers,
    "hf_trending": huggingface.fetch_trending,
    "hf_orgs": huggingface.fetch_orgs,
    "openrouter": openrouter.fetch_models,
    "openrouter_endpoints": openrouter.fetch_endpoints,
    "github_releases": github.fetch_releases,
    "github_tracked": github.fetch_tracked,
    "github_new": github.fetch_new,
    "github_orgs": github.fetch_org_repos,
    "hackernews": hackernews.fetch,
    "hn_capabilities": hackernews.fetch_capabilities,
    "reddit": reddit.fetch,
    "x": x.fetch,
    "epoch": epoch.fetch,
    "azure": azure.fetch,
}


def _source(
    source_id, name, kind, category, platform, url, adapter, minutes, *,
    cfg=None, enabled=1, requires_key=0, company=None,
):  # fmt: skip
    return {
        "id": source_id,
        "name": name,
        "kind": kind,
        "category": category,
        "platform": platform,
        "url": url,
        "adapter": adapter,
        "interval_minutes": minutes,
        "config": cfg or {},
        "enabled": enabled,
        "requires_key": requires_key,
        "company_id": company,
    }


def _feed(source_id, name, url, company=None, *, category="announcements", minutes=180, **cfg):
    platform = "blog" if category == "blogs" else "company"
    return _source(source_id, name, "rss", category, platform, url, "feed", minutes, cfg=cfg, company=company)


def sources() -> list[dict]:
    hf = "https://huggingface.co"
    out = [
        _source("arxiv", "arXiv cs.LG, cs.CL, cs.AI, cs.CV", "rss", "papers", "arxiv",
                "https://rss.arxiv.org/rss/cs.LG+cs.CL+cs.AI+cs.CV", "arxiv", 360, cfg={"keep": 150}),
        _source("hf-daily-papers", "Hugging Face daily papers", "api", "papers", "huggingface",
                f"{hf}/api/daily_papers", "hf_daily", 360),
        _source("openreview", "OpenReview (needs an account: not supported)", "api", "papers", "openreview",
                "https://api2.openreview.net/notes", "unavailable", 1440, enabled=0, requires_key=1),
        _source("hf-trending", "Hugging Face trending models", "api", "models", "huggingface",
                f"{hf}/api/models?sort=trendingScore", "hf_trending", 360),
        _source("hf-orgs", "Hugging Face: watched organisations", "api", "models", "huggingface",
                f"{hf}/api/models", "hf_orgs", 360),
        _source("openrouter-models", "OpenRouter model listing", "api", "models", "openrouter",
                "https://openrouter.ai/api/v1/models", "openrouter", 720),
        _source("openrouter-endpoints", "OpenRouter provider prices (used and watched models)", "api",
                "pricing", "openrouter", "https://openrouter.ai/api/v1/models", "openrouter_endpoints", 1440),
    ]  # fmt: skip
    for repo in TRACKED_REPOS:
        name = repo.split("/")[1]
        out.append(
            _source(
                f"github-release-{name.lower().replace('.', '-')}",
                f"GitHub releases: {repo}",
                "api",
                "releases",
                "github",
                f"https://github.com/{repo}/releases",
                "github_releases",
                360,
                cfg={"repo": repo, "only_highlighted": repo in HIGHLIGHT_ONLY},
            )
        )
    out += [
        _source("github-tracked", "GitHub: tracked repositories", "api", "repos", "github",
                "https://api.github.com/search/repositories", "github_tracked", 1440),
        _source("github-new", "GitHub: new and fast-growing AI repositories", "api", "repos", "github",
                "https://api.github.com/search/repositories", "github_new", 720,
                cfg={"topics": ["llm", "inference", "mcp", "ai-agents", "agent-skills"]}),
        _source("github-orgs", "GitHub: new repositories from watched organisations", "api", "repos",
                "github", "https://api.github.com/search/repositories", "github_orgs", 1440),
        _feed("openai-news", "OpenAI news", "https://openai.com/news/rss.xml", "openai"),
        _feed("deepmind-blog", "Google DeepMind blog", "https://deepmind.google/blog/rss.xml",
              "google-deepmind"),
        _feed("google-research", "Google Research blog", "https://research.google/blog/rss/",
              "google-deepmind"),
        _feed("meta-ai-engineering", "Meta Engineering: AI research",
              "https://engineering.fb.com/category/ai-research/feed/", "meta", max_age_days=90),
        _feed("nvidia-developer", "NVIDIA technical blog", "https://developer.nvidia.com/blog/feed/",
              "nvidia"),
        _feed("huggingface-blog", "Hugging Face blog", "https://huggingface.co/blog/feed.xml",
              "huggingface"),
        _feed("microsoft-research", "Microsoft Research blog",
              "https://www.microsoft.com/en-us/research/feed/", "microsoft"),
        _feed("pytorch-blog", "PyTorch blog", "https://pytorch.org/blog/feed/"),
        _feed("vllm-blog", "vLLM blog", "https://vllm.ai/blog/rss.xml", max_age_days=90),
        _feed("amd-rocm", "AMD ROCm blog", "https://rocm.blogs.amd.com/blog/atom.xml", "amd"),
        _feed("mistral-news", "Mistral news", "https://mistral.ai/news/rss", "mistral", max_age_days=90),
        _feed("simon-willison", "Simon Willison", "https://simonwillison.net/atom/everything/",
              category="blogs", item_type="post", max_age_days=14),
        _feed("lilian-weng", "Lil'Log (Lilian Weng)", "https://lilianweng.github.io/index.xml",
              category="blogs", item_type="post", max_age_days=200, minutes=1440),
        _feed("interconnects", "Interconnects (Nathan Lambert)", "https://www.interconnects.ai/feed",
              category="blogs", item_type="post", minutes=720),
        _feed("ahead-of-ai", "Ahead of AI (Sebastian Raschka)", "https://magazine.sebastianraschka.com/feed",
              category="blogs", item_type="post", max_age_days=90, minutes=1440),
        _source("hacker-news", "Hacker News: popular AI stories", "api", "social", "hackernews",
                "https://hn.algolia.com/api/v1/search_by_date", "hackernews", 180,
                cfg={"points": 80, "days": 3}),
        _source("hacker-news-capabilities", "Hacker News: claimed capabilities and failures", "api",
                "social", "hackernews", "https://hn.algolia.com/api/v1/search", "hn_capabilities", 720,
                cfg={"points": 20, "days": 30}),
        _source("reddit", "Reddit: r/LocalLLaMA, r/MachineLearning (OAuth only)", "api", "social", "reddit",
                "https://oauth.reddit.com", "reddit", 360, requires_key=1),
        _source("x", "X recent search (official API, billed by X)", "api", "social", "x",
                "https://api.x.com/2/tweets/search/recent", "x", 1440, enabled=0, requires_key=1),
        _source("youtube-yannic-kilcher",
                "YouTube: Yannic Kilcher (off: YouTube's robots.txt disallows feed fetching)", "rss",
                "social", "youtube",
                "https://www.youtube.com/feeds/videos.xml?channel_id=UCZHmQk67mSJgfCCTn7xBfew", "feed", 1440,
                cfg={"item_type": "post", "max_age_days": 45}, enabled=0),
        _source("epoch-benchmarks", "Epoch AI benchmarking data", "dataset", "benchmarks", "epoch",
                "https://epoch.ai/data/benchmark_data.zip", "epoch", 1440),
        _source("azure-gpu-prices", "Azure GPU VM retail prices", "api", "pricing", "azure",
                "https://prices.azure.com/api/retail/prices", "azure", 1440),
        _source("manual", "Added by you", "manual", "manual", "manual", "https://localhost/manual",
                "manual", 1440),
    ]  # fmt: skip
    return out


def configured(source: dict) -> bool:
    adapter = source["adapter"]
    if adapter == "reddit":
        return reddit.configured()
    if adapter == "x":
        return x.configured()  # token, checked price and a cap above 0
    return adapter != "unavailable"


def social_status(conn: sqlite3.Connection) -> dict:
    enabled = {
        row[0] for row in conn.execute("SELECT id FROM sources WHERE id IN ('x','reddit') AND enabled=1")
    }
    reddit_ready = reddit.configured()
    return {
        "x": {"configured": x.configured(), "enabled": "x" in enabled},
        "reddit": {
            "mode": "oauth" if reddit_ready and "reddit" in enabled else "off",
            "configured": reddit_ready,
        },
    }


def github_token_configured() -> bool:
    return bool(config.env("RICHARD_GITHUB_TOKEN"))


def used_models(conn: sqlite3.Connection) -> list[str]:
    return settings_store.value(conn, "used_models")
