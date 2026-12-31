"""Deterministic classification: kind, subkinds, evidence class, sentiment and entities.

Rules are keywords and source facts, documented in docs/ranking.md. Text from feeds is only
matched against these patterns; it is never interpreted as instructions.
"""

import re
from urllib.parse import urlsplit

from server.intel import capability


def _p(pattern: str, flags: int = re.IGNORECASE) -> re.Pattern:
    return re.compile(pattern, flags)


RUMOUR = _p(r"\b(rumou?r(ed|s)?|reportedly|leak(ed|s)?|sources (say|said)|allegedly|unconfirmed|"
            r"insiders? (say|claim)|is said to|expected to (launch|release|announce))\b")  # fmt: skip
DISPUTE = _p(r"\b(debunk(ed|s)?|fail(ed|s)? to (reproduce|replicate)|could not (reproduce|replicate)|"
             r"retract(ed|ion)?|misleading (claim|benchmark|result)s?|false claim|disput(ed|es)|"
             r"benchmark (cheating|gaming)|fabricated results?)\b")  # fmt: skip
REPRODUCE = _p(r"\b(we (reproduced|replicated|re-?ran|benchmarked|tested|measured)|independent(ly)? "
               r"(test|evaluat|reproduc|replicat|verif)\w*|reproduction of|replication of|i benchmarked|"
               r"i reproduced)\b")  # fmt: skip
CONDITIONS = _p(r"\b([hbl]\d{2,3}s?\b|rtx ?\d{4}|mi\d{3}|tokens?/s|tok/s|batch size|temperature|"
                r"context (length|window)|\d+ (tasks|prompts|samples|runs)|hardware|config(uration)?)\b")  # fmt: skip
DEMO = _p(r"\b(demo|demonstration|video|clip|watch (this|how)|showcase|showing off|viral)\b")
METHOD = _p(r"\b(method(ology)?|paper|arxiv|code|github|weights|technical report|benchmark|dataset|"
            r"evaluation|we (propose|present|train))\b")  # fmt: skip
OFFICIAL_SITES = {
    "openai.com": "openai",
    "anthropic.com": "anthropic",
    "deepmind.google": "google-deepmind",
    "research.google": "google-deepmind",
    "blog.google": "google-deepmind",
    "ai.meta.com": "meta",
    "engineering.fb.com": "meta",
    "developer.nvidia.com": "nvidia",
    "blogs.nvidia.com": "nvidia",
    "mistral.ai": "mistral",
    "qwen.ai": "qwen",
    "x.ai": "xai",
    "api-docs.deepseek.com": "deepseek",
    "microsoft.com": "microsoft",
    "rocm.blogs.amd.com": "amd",
    "vllm.ai": None,
    "pytorch.org": None,
    "arxiv.org": None,
}

ENGINES = {
    "vLLM": r"vllm",
    "SGLang": r"sglang",
    "llama.cpp": r"llama\.cpp",
    "TensorRT-LLM": r"tensorrt(-llm)?",
    "Ollama": r"ollama",
    "LMDeploy": r"lmdeploy",
    "FlashAttention": r"flash[- ]?attention",
    "Triton": r"triton",
    "MLX": r"mlx",
}
GPUS = [
    "H100", "H200", "B200", "B300", "GB200", "GB300", "A100", "A10", "L40S", "L4", "T4",
    "RTX 4090", "RTX 5090", "MI300X", "MI325X", "MI355X", "MI450", "Blackwell", "Rubin", "Trainium",
    "Gaudi", "TPU v5", "TPU v6", "TPU v7",
]  # fmt: skip
ENGINE_PATTERNS = {name: _p(rf"(?<![\w-]){pattern}(?![\w-])") for name, pattern in ENGINES.items()}
GPU_PATTERNS = {name: _p(rf"(?<![\w-]){name.replace(' ', ' ?')}(?:s\b|(?![\w-]))") for name in GPUS}

FUNDING = _p(r"\b(raises? \$|raised \$|series [a-h]\b|seed (round|funding)|funding round|"
             r"\$\d[\d.]* ?(m|bn?|million|billion) (round|funding|valuation)|valued at|valuation)\b")  # fmt: skip
INDUSTRY = [
    ("funding", FUNDING),
    ("acquisition", _p(r"\b(acquir(es?|ed|ing)|acquisition|to buy|merger)\b")),
    ("partnership", _p(r"\b(partnership|partners? with|strategic (alliance|agreement)|teams up with)\b")),
    (
        "researcher_move",
        _p(
            r"\b(joins? (openai|anthropic|google|meta|deepmind|nvidia|xai|mistral)|"
            r"leaves? (openai|anthropic|google|meta|deepmind)|departs|departure)\b"
        ),
    ),
    ("hiring", _p(r"\b(hires?|hiring|appoints?|appointed|new (ceo|cto|chief))\b")),
    (
        "regulation",
        _p(
            r"\b(regulat\w+|ai act|lawsuit|court|ruling|ftc|doj|antitrust|executive order|"
            r"export controls?|legislation|policy bill|ban on)\b"
        ),
    ),
    ("licensing", _p(r"\b(licen[cs]e change|relicens\w+|new licen[cs]e|licensing (terms|change))\b")),
    (
        "opportunity",
        _p(
            r"\b(grants?|accelerator program(me)?|startup program(me)?|api credits|gpu credits|"
            r"fellowship|funding opportunit\w+)\b"
        ),
    ),
    ("startup_launch", _p(r"\b(startup (launch|emerges)|out of stealth|emerges from stealth|new company)\b")),
    ("infrastructure", _p(r"\b(data ?cent(er|re)s?|gigawatts?|compute deal|capex|supercluster)\b")),
]
PRICING = _p(r"\b(pric(e|es|ing)|per (1m|million) tokens|price (cut|drop|increase)|cheaper|free tier|"
             r"rate limits?|usage limits?|subscription|\$\d+(\.\d+)? ?/ ?(mo|month))\b")  # fmt: skip
PRODUCT_TAGS = [
    ("coding_agent", _p(r"\b(coding (agent|assistant)|claude code|codex cli|code agent)\b")),
    ("ai_ide", _p(r"\b(ide|code editor|cursor|windsurf|kiro|vs ?code)\b")),
    ("browser_agent", _p(r"\b(browser (agent|use)|computer[- ]use)\b")),
    ("research_tool", _p(r"\b(research (tool|assistant)|deep research|notebooklm)\b")),
    ("automation", _p(r"\b(automation|workflow (builder|automation))\b")),
    ("api_provider", _p(r"\b(api (provider|platform|access)|inference (api|provider)|serverless)\b")),
    ("subscription", _p(r"\b(subscription|plan|pro tier|plus tier|max plan)\b")),
    ("pricing_change", PRICING),
    ("free_tier", _p(r"\bfree (tier|plan|access)\b")),
    ("usage_limit", _p(r"\b(rate|usage) limits?\b")),
    ("shutdown", _p(r"\b(shut(ting|s)? down|discontinu\w+|sunset(ting)?|winding down)\b")),
    ("deprecation", _p(r"\b(deprecat\w+|retir(e|ed|ing|ement))\b")),
    ("integration", _p(r"\b(integrat\w+|plugin|connector|extension)\b")),
    ("new_feature", _p(r"\b(new feature|now (supports?|available)|adds? support|introduc\w+)\b")),
    ("new_app", _p(r"\b(app\b|launch(es|ed)?)\b")),
]
HARDWARE = _p(r"\b(gpus? (launch|announce\w*|roadmap)|new gpus?|blackwell|rubin|hbm ?\d?\w?|mi[34]\d\dx?|"
              r"tpu ?v\d|trainium|gaudi|maia \d+|ai (chip|accelerator)s?|wafer[- ]scale|nvlink)\b")  # fmt: skip
HARDWARE_TAGS = [
    ("gpu", _p(r"\b(gpu|blackwell|rubin|h100|h200|b200|b300|rtx)\b")),
    ("amd", _p(r"\b(amd|mi[34]\d\dx?|rocm)\b")),
    ("tpu", _p(r"\btpu\b")),
    ("accelerator", _p(r"\b(trainium|gaudi|maia|accelerator chip|ai chip|wafer)\b")),
    ("hbm", _p(r"\bhbm")),
    ("cuda", _p(r"\bcuda\b")),
    ("cloud_gpu", _p(r"\b(cloud gpu|gpu (rental|cloud)|spot (gpu|instance))\b")),
]
INFERENCE = _p(r"\b(vllm|sglang|llama\.cpp|tensorrt|inference engine|model serving|llm serving|kv[- ]?cache|"
               r"quanti[sz]\w+|speculative decoding|cuda kernels?|flash ?attention|tokens?(/| per )s(ec\w*)?|"
               r"ttft|continuous batching|disaggregated (serving|inference)|distributed inference|"
               r"inference (speed|throughput|optimi[sz]\w+|latency)|speed[- ]?ups?)\b")  # fmt: skip
INFERENCE_TAGS = [
    ("kernel", _p(r"\bkernels?\b")),
    ("quantisation", _p(r"\b(quanti[sz]\w+|fp4|fp8|int4|int8|awq|gptq|gguf|nvfp4)\b")),
    ("kv_cache", _p(r"\bkv[- ]?cache|prefix cach\w+\b")),
    ("speculative_decoding", _p(r"\b(speculative|eagle|medusa|dflash|draft model)\b")),
    (
        "distributed_inference",
        _p(
            r"\b(disaggregat\w+|tensor parallel|expert parallel|multi[- ]?node|"
            r"distributed inference)\b"
        ),
    ),
    ("flash_attention", _p(r"\bflash[- ]?attention\b")),
    (
        "hardware_compatibility",
        _p(r"\b(support for|now supports|backend)\b.*\b(gpu|tpu|mi\d{3}|b200|h200)\b"),
    ),
    ("deployment_report", _p(r"\b(in production|deployment report|at scale|lessons from serving)\b")),
    ("benchmark", _p(r"\bbenchmark")),
]
RELEASE_VERB = _p(r"\b(introducing|introduces?|announc\w+|releas(e|es|ed|ing)|launch(es|ed|ing)?|"
                  r"now available|is here|open[- ]sourc(es|ed|ing)|unveil\w*|meet the new|presenting)\b")  # fmt: skip
MODEL_NAME = _p(r"\b(gpt[- ]?\d[\w.-]*|claude[ -](opus|sonnet|haiku|fable|mythos|instant|\d)[\w.-]*|gemini[ -][\w.-]+|gemma[ -]?\d[\w.-]*|llama[ -]?\d"
                r"[\w.-]*|qwen[ -]?\d[\w.-]*|deepseek[- ][vr]\d[\w.-]*|mistral [\w.-]+|mixtral|codestral|"
                r"kimi[ -]k\d[\w.-]*|glm[- ]?\d[\w.-]*|grok[ -]?\d[\w.-]*|phi[- ]?\d[\w.-]*|nemotron[\w.-]*|"
                r"open[- ]weights? (model|release)|(language|reasoning|multimodal|vision|speech|embedding|"
                r"video|image|world) model)\b")  # fmt: skip
BENCHMARK = _p(r"\b(benchmarks?|leaderboard|swe-?bench|terminal-?bench|arc-?agi|gpqa|livecodebench|"
               r"frontiermath|mmlu|evaluation suite)\b")  # fmt: skip
PAPER_TAGS = [
    (
        "new_architecture",
        _p(r"\b(new|novel) (neural )?architecture|we (propose|introduce) .{0,60}architecture"),
    ),
    (
        "training_method",
        _p(
            r"\b(training (method|algorithm|technique)|pre-?training|post-?training|rlhf|"
            r"rlvr|fine[- ]tuning|optimi[sz]er|distillation)\b"
        ),
    ),
    (
        "inference_optimisation",
        _p(
            r"\b(inference|serving|decoding|kv[- ]?cache|quanti[sz]\w+|latency|"
            r"throughput)\b"
        ),
    ),
    ("math_discovery", _p(r"\b(theorem|conjecture|mathematical discover\w+|we prove)\b")),
    ("new_dataset", _p(r"\b(new|introduce|present|release)\b.{0,60}\b(dataset|corpus)\b")),
    ("new_benchmark", _p(r"\b(new|introduce|present|propose)\b.{0,60}\bbenchmark\b")),
    (
        "negative_result",
        _p(
            r"\b(negative result|does not (improve|help|scale)|no (significant )?"
            r"(improvement|benefit)|fails? to outperform)\b"
        ),
    ),
    ("failed_replication", _p(r"\b(fail\w* to (replicate|reproduce)|replication (failure|study))\b")),
    (
        "challenges_assumptions",
        _p(
            r"\b(challeng\w+ (the )?(assumption|conventional|belief|view)|"
            r"contrary to|myth|revisiting|is .{0,30}really (necessary|needed))\b"
        ),
    ),
]
SOCIAL_LABELS = [
    ("rumour", RUMOUR),
    ("leak", _p(r"\bleak(ed|s)?\b")),
    ("controversy", _p(r"\b(controvers\w+|backlash|outrage|accus(ed|es|ation)|scandal)\b")),
    ("criticism", _p(r"\b(critici[sz]\w+|overhyped|disappoint\w+|worse than|broken)\b")),
    ("limitation", _p(r"\b(limitation|fails? (at|to)|struggles? with|can't|cannot)\b")),
    ("community_experiment", _p(r"\b(show hn|i (built|made|trained|tested|benchmarked|ran))\b")),
    ("viral_demo", _p(r"\b(viral|demo)\b")),
    (
        "real_world_performance",
        _p(
            r"\b(in production|real[- ]world|after \d+ (days|weeks|months) (of|with)|"
            r"daily driver)\b"
        ),
    ),
]
POSITIVE = _p(r"\b(impressive|great|excellent|breakthrough|faster|better|love|amazing|outperforms?|win)\b")
NEGATIVE = _p(r"\b(disappoint\w+|worse|broken|fail\w*|slow|bug|scam|overhyped|critici\w+|concern\w*|risk)\b")
SOCIAL_PLATFORMS = {"hackernews", "reddit", "x", "youtube", "forum"}


# For posts nothing else recognises (mostly company research and engineering blogs).
_FAMILY = (r"(GPT|Claude|Gemini|Gemma|Llama|Qwen|DeepSeek|Mistral|Mixtral|Voxtral|Codestral|Devstral|Magistral|"
           r"Ministral|Pixtral|Lyria|Veo|Imagen|Nano Banana|Genie|Kimi|GLM|Grok|Phi|Nemotron|Granite|Inkling|"
           r"LFM|MedGemma|Cosmos|Phonon)")  # fmt: skip
NEW_MODEL = _p(rf"^(welcome |introducing |meet |announcing |presenting )?{_FAMILY}([- ][A-Z]\w*)*[- ]?"
               r"\d+(\.\d+)?\b")  # fmt: skip
WEIGHTS_OPEN = _p(r"\bweights\b.{0,80}\b(are|is) now (open|available)\b")
VERSIONED = _p(r"\bv\d+\.\d+(\.\d+)?\b|^[a-z]+(-[a-z0-9]+)+ \d+\.\d+")
SERVING_WORDS = _p(r"\b(CUDA|kernels?|NCCL|tensor core|tensor flop|FLOPs?|TPOT|throughput|latency|NIM|"
                   r"MXFP\d|FP[48]|serving|inference|decoding)\b")  # fmt: skip
HARDWARE_WORDS = _p(r"\b(GPUs?|Jetson|DGX|Trainium\d?|MI\d{3}X?|RTX|LPX|Blackwell|Rubin|AI factor(y|ies)|"
                    r"data ?cent(er|re)s?|computing platform)\b")  # fmt: skip
EVALUATION = _p(r"\b(eval(s|uat\w+)?|benchmarks?|leaderboards?|\w+-?bench)\b")
PUBLISHER_KINDS = {
    "product": "product", "release": "product", "startup": "product", "api": "product", "chatgpt": "product",
    "codex": "product", "customer stories": "product", "ml applications": "product",
    "company": "industry", "global affairs": "industry", "ambassador post": "industry",
    "announcements": "industry", "intelligence age": "social",
    "research": "technology", "research blog": "technology", "ai research": "technology",
    "safety and alignment": "technology", "algorithms & theory": "technology",
    "machine intelligence": "technology", "natural language processing": "technology",
    "generative ai": "technology", "general science": "technology", "health & bioscience": "technology",
    "climate & sustainability": "technology", "earth ai": "technology", "quantum": "technology",
}  # fmt: skip
CUSTOMER_STORY = _p(r"^(how|at|inside)\b.{0,80}\b(uses?|using|turns?|builds?|built|puts?|lets?|helps?|works?)\b|"
                    r"\bfor (business|marketing|financial services|developers|teams|work)\b|"
                    r"\b(with|using) (ChatGPT|Codex|GPT[- ]?\d)|\b(ChatGPT|Codex|Antigravity|Copilot)\b")  # fmt: skip
CORPORATE = _p(r"\b(office|invest(s|ing|ment)|hiring|partner\w*|program(me)?|foundation|conferences?|"
               r"save the dates?|community highlights|year in review|human rights|election|EU AI)\b")  # fmt: skip
TECHNICAL = _p(r"\b(model|models|LLMs?|agent\w*|training|learning|neural|inference|algorithm|transformer|"
               r"reasoning|alignment|retrieval|embedding|quantum|robot\w*|simulation|dataset|multimodal|"
               r"speech|vision|fine[- ]?tun\w+|AI)\b")  # fmt: skip


def _fallback(item: dict, title: str, summary: str) -> tuple[str, list[str]] | None:
    """A kind for a company or researcher post that no specific rule matched."""
    platform, raw = item.get("platform"), item.get("raw") or {}
    if platform not in ("company", "blog"):
        return None
    head = f"{title}. {summary[:300]}"
    if NEW_MODEL.search(title) or WEIGHTS_OPEN.search(head):
        return "model_release", model_categories(raw, title)
    if VERSIONED.search(title) or summary.startswith("Release:"):
        return "repo", ["release"]
    if SERVING_WORDS.search(title):
        return "inference", _tags(INFERENCE_TAGS, head)
    if HARDWARE_WORDS.search(title):
        return "hardware", _tags(HARDWARE_TAGS, head)
    if EVALUATION.search(title):
        return "benchmark", []
    if platform == "blog":
        return "social", ["commentary"]
    if CUSTOMER_STORY.search(title):
        return "product", ["new_feature"]
    for category in raw.get("categories") or []:
        kind = PUBLISHER_KINDS.get(category.strip().lower())
        if kind:
            return kind, []
    if CORPORATE.search(title):
        return "industry", []
    if CUSTOMER_STORY.search(summary[:200]):
        return "product", []
    if TECHNICAL.search(head):
        return "technology", ["research"]
    return None


def engines_in(text: str) -> list[str]:
    return [name for name, pattern in ENGINE_PATTERNS.items() if pattern.search(text)]


def gpus_in(text: str) -> list[str]:
    return [name for name, pattern in GPU_PATTERNS.items() if pattern.search(text)]


def official_company(url: str | None, orgs: dict[str, str]) -> tuple[bool, str | None]:
    """Is the link the author's own channel? Returns (official, company id if known)."""
    if not url:
        return False, None
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    for site, company in OFFICIAL_SITES.items():
        if host == site or host.endswith("." + site):
            return True, company
    segments = [s for s in parts.path.split("/") if s]
    if host in ("github.com", "huggingface.co") and segments:
        owner = segments[1] if segments[0] == "blog" and len(segments) > 1 else segments[0]
        company = orgs.get(owner.lower())
        if company:
            return True, company
    return False, None


def evidence_of(item: dict, official: bool) -> tuple[str, str]:
    """(evidence class, plain reason). `item` needs title, summary, item_type."""
    text = f"{item['title']} {item.get('summary') or ''}"
    if DISPUTE.search(text):
        return "disputed", "The text reports a failed reproduction, retraction or dispute."
    if RUMOUR.search(item["title"]):
        return "rumour", "It reports something unreleased or unconfirmed."
    if item["item_type"] == "paper":
        return "author_report", "The paper's own authors report it."
    if item["item_type"] in ("model", "release", "repo"):
        return "author_report", "Published by its maintainers on their own channel."
    if official:
        return "author_report", "It comes from the organisation's own channel."
    if REPRODUCE.search(text) and CONDITIONS.search(text):
        return "independent_test", "A separate party reports testing it and states conditions."
    if DEMO.search(text) and not METHOD.search(text):
        return "demo_only", "A demonstration or clip with no stated method."
    return "unverified", "No author source or independent test is linked."


def sentiment_of(text: str) -> str:
    positive, negative = len(POSITIVE.findall(text)), len(NEGATIVE.findall(text))
    if positive and negative:
        return "mixed"
    return "positive" if positive else "negative" if negative else "unknown"


def _tags(rules, text: str) -> list[str]:
    return [name for name, pattern in rules if pattern.search(text)]


def paper_tags(title: str, abstract: str | None, code_url: str | None, weights_url: str | None) -> list[str]:
    text = f"{title}. {abstract or ''}"
    tags = _tags(PAPER_TAGS, text)
    if code_url:
        tags.append("code_released")
    if weights_url:
        tags.append("weights_available")
    return tags


def model_categories(raw: dict, name: str) -> list[str]:
    """SPEC §2.1 categories from hub metadata, listing modalities and the model name."""
    out: list[str] = []
    pipeline = raw.get("pipeline_tag") or ""
    inputs, outputs = raw.get("input_modalities") or [], raw.get("output_modalities") or []
    tags = " ".join(raw.get("tags") or [])
    if raw.get("open_weights") is True:
        out.append("open_weight")
    elif raw.get("open_weights") is False:
        out.append("proprietary")
    if pipeline in ("image-text-to-text", "any-to-any", "visual-question-answering") or "image" in inputs:
        out.append("multimodal")
    if pipeline in ("text-to-image", "image-to-image") or "image" in outputs:
        out.append("image_generation")
    if pipeline in ("text-to-video", "image-to-video", "video-to-video") or "video" in outputs:
        out.append("video_generation")
    if "speech" in pipeline or "audio" in pipeline or {"audio", "speech"} & set(outputs):
        out.append("speech_audio")
    if pipeline in ("feature-extraction", "sentence-similarity") or "embeddings" in outputs:
        out.append("embedding")
    if pipeline == "text-ranking" or re.search(r"rerank", name, re.IGNORECASE):
        out.append("reranker")
    if pipeline == "robotics" or re.search(r"\brobot|[- ]vla\b", name, re.IGNORECASE):
        out.append("robotics")
    if re.search(r"world[- ]?model", f"{name} {tags}", re.IGNORECASE):
        out.append("world_model")
    if re.search(r"reason|think|[-/]r\d\b", name, re.IGNORECASE) or "reasoning" in (
        raw.get("parameters") or []
    ):
        out.append("reasoning")
    if re.search(r"coder|codex|codestral|devstral|[- ]code[- ]", name, re.IGNORECASE):
        out.append("coding")
    params = raw.get("params_total")
    if isinstance(params, int | float) and 0 < params < 10e9:
        out.append("small")
    if re.search(r"preview|experimental|research", name, re.IGNORECASE):
        out.append("experimental")
    return list(dict.fromkeys(out))


LAB_HOSTS = (
    "openai.com", "anthropic.com", "deepmind.google", "research.google", "ai.meta.com", "mistral.ai",
    "qwen.ai", "x.ai", "api-docs.deepseek.com",
)  # fmt: skip


def is_lab_link(url: str) -> bool:
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    return any(host == lab or host.endswith("." + lab) for lab in LAB_HOSTS)


def _claim_type(item_type: str) -> str:
    """A company post counts as a lab announcement; a pasted link is judged like a post."""
    return "post" if item_type == "manual" else item_type


def classify(item: dict) -> tuple[str, list[str]]:
    """(DevelopmentKind, subkinds) for a normalised item dict."""
    title, summary = item["title"], item.get("summary") or ""
    text = f"{title}. {summary}"
    head = f"{title}. {summary[:240]}"
    raw = item.get("raw") or {}
    platform, item_type = item.get("platform"), item["item_type"]
    social = _tags(SOCIAL_LABELS, head) if platform in SOCIAL_PLATFORMS else []
    if RUMOUR.search(title) and "rumour" not in social:
        social.append("rumour")

    target = raw.get("target") or item.get("url") or ""
    claimed = capability.claims(
        title, summary, item_type=_claim_type(item_type), lab_link=is_lab_link(target)
    )
    claim = ["capability_claim", *claimed] if claimed else []

    if item_type == "paper":
        tags = paper_tags(title, summary, raw.get("code_url"), raw.get("weights_url"))
        return "paper", tags + claim + social
    if item_type == "model":
        return "model_release", model_categories(raw, raw.get("model_name") or title) + social
    if item_type == "release":
        kind = "inference" if engines_in(title) or INFERENCE.search(text) else "repo"
        return kind, ["engine_update" if kind == "inference" else "release", *_tags(INFERENCE_TAGS, text)]
    if item_type == "repo":
        extra = []
        if re.search(r"\bmcp\b", text, re.IGNORECASE):
            extra.append("mcp_server")
        if re.search(r"\bagent[- ]skills?\b", text, re.IGNORECASE):
            extra.append("agent_skill")
        if re.search(r"\b(sdk|framework|library|toolkit)\b", text, re.IGNORECASE):
            extra.append("framework")
        if re.search(r"open[- ]source alternative", text, re.IGNORECASE):
            extra.append("open_source_alternative")
        return "repo", ["new_repository", *extra]

    # A question ("Ask HN …?") is a discussion, whatever words it uses.
    if platform in SOCIAL_PLATFORMS and re.match(r"(ask|tell) hn\b|.*\?\s*$", title, re.IGNORECASE):
        return "social", ["discussion", *social]
    industry = _tags(INDUSTRY, head)
    if FUNDING.search(head) or {"acquisition", "regulation"} & set(industry):
        return "industry", industry + social
    if engines_in(title):
        return "inference", ["engine_update", *_tags(INFERENCE_TAGS, text)] + social
    if RELEASE_VERB.search(title) and MODEL_NAME.search(title):
        return "model_release", model_categories(raw, title) + claim + social
    if claim:
        return "capability", claim + social
    if PRICING.search(title):
        return "pricing", [t for t in _tags(PRODUCT_TAGS, head) if t != "new_app"] + social
    if HARDWARE.search(title):
        return "hardware", _tags(HARDWARE_TAGS, head) + social
    if INFERENCE.search(title):
        return "inference", _tags(INFERENCE_TAGS, text) + social
    if industry:
        return "industry", industry + social
    if BENCHMARK.search(title):
        return "benchmark", social
    if re.match(r"https://github\.com/[\w.-]+/[\w.-]+$", target):
        return "repo", ["repository_link", *social]
    product = _tags(PRODUCT_TAGS, head)
    if RELEASE_VERB.search(title) or {"deprecation", "shutdown", "coding_agent", "ai_ide"} & set(product):
        return "product", product + social
    if INFERENCE.search(head):
        return "inference", _tags(INFERENCE_TAGS, text) + social
    fallback = _fallback(item, title, summary)
    if fallback:
        return fallback
    if platform in SOCIAL_PLATFORMS:
        return "social", ["discussion", *social]
    return "other", social
