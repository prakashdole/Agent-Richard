"""Extraordinary capability claims (SPEC §2.2): an AI actor and a claimed feat or failure, together.

A claim is only a candidate. It says what a source asserts, never that it is true. The title is
read first; a lab post's or paper's summary is read sentence by sentence for fewer categories.
Rules are documented in docs/ranking.md.
"""

import re

from server.intel.textutil import sentences


def _p(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


_ACTOR = (
    r"\b(AI|A\.I\.|LLMs?|models?|agents?|chatbots?|neural net\w*|robots?|GPT[- ]?[\w.]*\d[\w.]*|GPT-\w+|"
    r"ChatGPT|Claude|Opus|Sonnet|Gemini|DeepSeek|Qwen|Grok|Kimi|Llama|Mistral|Codex|Copilot|Astra|"
    r"(?-i:Alpha[A-Z]\w+)|OpenAI|Anthropic|DeepMind)\b"
)
ACTOR = _p(_ACTOR)
# One character of the same sentence: a full stop inside "5.6" or "llama.cpp" does not end it.
_C = r"(?:[^.?!]|\.(?=\w))"
# Questions, opinions, how-tos and company affairs are talk about AI, not a demonstrated feat.
NOT_A_CLAIM = _p(
    r"\?(\s|$)|^(ask|show) hn\b|^(why|how to|how i|how we|should|what|i'm|i am|on the|the case|"
    r"everyone|everything)\b|\b(tutorial|guide|course|podcast|opinion|lessons|polic(y|ies)|privacy|bans?|"
    r"banned|lawsuit|sues?|patents?|statement|terms of (service|use)|trust(ed)?|safeguards?|"
    r"worry|worried|prompted to|in 2050)\b"
)
_CONJECTURE = r"(conjectures?|open problems?|theorems?|hypothes[ie]s|erd[őo]s problems?)"
_PROVED = r"(solv\w+|prov(e|es|ed|en|ing)|disprov\w+|resolv\w+|settl\w+|refut\w+|crack\w+)"
# category -> pattern, in the order a claim is named when several match
RULES: list[tuple[str, re.Pattern]] = [
    (
        "math_solution",
        _p(
            rf"\b{_PROVED}\b{_C}{{0,80}}\b{_CONJECTURE}\b|"
            rf"\b{_CONJECTURE}\b{_C}{{0,60}}\b(is |was |has been |have been )?(solved|proved|proven|disproved|"
            rf"disproven|resolved|false|refuted)\b|"
            r"\bproofs? (of|for) " + _C + r"{0,80}\b(conjectures?|theorems?|hypothes[ie]s)\b|"
            r"\bproof discovery\b|\bclaims? (a )?proofs?\b|\bmath(ematics)? (problem|olympiad)s? solved\b"
        ),
    ),
    ("document_reconstruction", _p(
        r"\b(reconstruct\w*|restor\w*|decipher\w*|reassembl\w*)\b" + _C + r"{0,40}\b(shredded|burn(ed|t)|damaged|"
        r"charred|scrolls?|documents?|manuscripts?)\b|\bshredded documents?\b"
    )),
    ("lip_reading", _p(r"\blip[- ]?read\w*|\breads? lips\b")),
    ("algorithm_discovery", _p(
        r"\b(discover\w*|finds?|found|finding|invent\w*)\b" + _C + r"{0,40}\b(faster|better|new|improved|shorter)\b"
        r"" + _C + r"{0,30}\b(algorithms?|formulas?)\b"
    )),
    ("scientific_discovery", _p(
        r"\b(discover\w*|uncover\w*|identif\w+)\b" + _C + r"{0,60}\b(new|novel|previously unknown)\b" + _C + r"{0,40}"
        r"\b(drugs?|materials?|molecules?|proteins?|antibiotics?|compounds?|mechanisms?|genes?|particles?)\b|"
        r"\b(helps?|helped|helping)\b" + _C + r"{0,30}\b(scientists|physicists|biologists|chemists|mathematicians|"
        r"researchers)\b" + _C + r"{0,40}\b(solve|discover|find|prove|make progress)\b|"
        r"\b(progress on|solves?|solved)\b" + _C + r"{0,30}\b(decades?[- ]old|long[- ]standing)\b|"
        r"\breconstruct\w*\b" + _C + r"{0,30}\b(molecular|protein) structures?\b|"
        r"\bscientific discover(y|ies)\b|\bbiological conjectures\b"
    )),
    ("physical_prediction", _p(
        r"\bpredict\w* (physical (events?|outcomes?)|collisions?|what happens next)\b|\bintuitive physics\b"
    )),
    ("visual_reasoning", _p(
        r"\b(solv\w+|beat\w*|pass\w+|aces?d?)\b" + _C + r"{0,30}\b(visual|spatial|geometry) (puzzles?|reasoning|test)\b"
    )),
    ("video_understanding", _p(
        r"\b(hours?[- ]long|feature[- ]length) videos?\b" + _C + r"{0,40}\b(understand\w*|answer\w*)\b|"
        r"\b(understands?|answers? questions about)\b" + _C + r"{0,30}\b(hours?[- ]long|feature[- ]length) videos?\b"
    )),
    ("robotics", _p(
        r"\brobot\w*\b" + _C + r"{0,60}\b(for the first time|breakthrough|autonomously)\b|"
        r"\bfirst\b" + _C + r"{0,40}\brobot\w*\b" + _C + r"{0,20}\bto\b"
    )),
    ("autonomous_software", _p(
        r"\b(autonomous(ly)?|on its own|without (any )?(human )?(help|intervention|supervision))\b" + _C + r"{0,60}"
        r"\b(built|builds|wrote|writes|coded|ported|fixe[sd]|refactored|shipped|created|engineered|optimi[sz]ed)\b|"
        r"\b(built|builds|wrote|writes|ported|fixe[sd]|refactored|shipped|created)\b" + _C + r"{0,60}"
        r"\b(autonomously|on its own|without (any )?(human )?(help|intervention|supervision))\b"
    )),
    ("long_running_agent", _p(
        r"\b(ran|runs?|running|worked|works?)\b" + _C + r"{0,30}\bfor \d+[- ]?(hours?|days?|weeks?)\b|"
        r"\b\d+[- ](hour|day|week)[- ](long )?(autonomous|agent)\w*|"
        r"\bin \d+ hours,? (it|they|the (model|agent)) (built|wrote|optimi[sz]ed|created|solved)\b|"
        r"\bautonomous(ly)? for (hours|days|weeks)\b|\blong[- ]horizon\b" + _C + r"{0,30}\boptimi[sz]ation\b"
    )),
    ("real_world_task", _p(
        r"\b(find|finds|found)\b" + _C + r"{0,30}\b\d{2,}\b" + _C + r"{0,30}\b(bugs?|vulnerabilit(y|ies)|zero[- ]days?)\b|"
        r"\b(finds?|found|discovers?|discovered)\b" + _C + r"{0,30}\b(zero[- ]day|critical vulnerabilit)"
    )),
    ("unexpected_behaviour", _p(
        rf"{_ACTOR}{_C}{{0,70}}\b(sabotag\w+|deceiv\w+|lied|lying|escap(es|ed|ing)|exfiltrat\w+|went rogue|"
        r"goes rogue|reward[- ]hack\w*|cheat(s|ed)|sandbag\w+|self[- ]preserv\w+|blackmail\w*|"
        r"schem(ed|es|ing)|made a discovery without|without (being )?ask(ed|ing)|without me asking|"
        r"on its own initiative)\b|"
        rf"\b(unexpected|emergent)\b{_C}{{0,40}}\bbehaviou?rs?\b{_C}{{0,40}}{_ACTOR}"
    )),
    ("failure_case", _p(
        rf"{_ACTOR}{_C}{{0,40}}\b(still )?(fails? (to|at)|failing (to|at)|cannot|can't|struggles? (to|with)|"
        r"falls? for|breaks? down (on|when)|gets? (it )?wrong|keeps? (breaking|ignoring|forgetting|hallucinating)|"
        r"ignores? (instructions|rules))\b"
    )),
    ("new_capability", _p(
        r"\bfirst (AI|model|LLM|system|agent)\b" + _C + r"{0,20}\bto\b|\bfor the first time\b|\bsuperhuman\b|"
        r"\b(out-?performs?|beats?|surpass\w*)\b" + _C + r"{0,20}\b(humans?|experts?|doctors?|physicists?|"
        r"mathematicians?|grandmasters?)\b|\b(major|mathematical|scientific) breakthrough\b|"
        r"\bbreakthrough in\b|\bsolves? (the |a )?" + _C + r"{0,40}\bmystery\b|"
        r"\bcan (now )?(reconstruct|decipher|lip[- ]?read|solve|prove)\b"
    )),
]  # fmt: skip
CATEGORIES = [name for name, _ in RULES]
# Abstracts and launch posts use "first" and "fails" loosely, so only concrete feats count there.
IN_LAB_SUMMARY = {
    "math_solution", "document_reconstruction", "lip_reading", "algorithm_discovery", "scientific_discovery",
    "autonomous_software", "long_running_agent", "real_world_task", "unexpected_behaviour",
}  # fmt: skip
IN_ABSTRACT = {"math_solution", "document_reconstruction", "lip_reading", "algorithm_discovery"}
# In an abstract the AI must be what did the maths, not merely be mentioned beside it.
AI_DID_IT = _p(
    rf"{_ACTOR}{_C}{{0,80}}\b({_PROVED}|discover\w*|finds?|found|reconstruct\w*|deciphers?|reads?)\b"
)


def _match(text: str, allowed: set[str] | None, actor_known: bool) -> list[str]:
    if not (actor_known or ACTOR.search(text)):
        return []
    return [name for name, pattern in RULES if (allowed is None or name in allowed) and pattern.search(text)]


def claims(title: str, summary: str | None, *, item_type: str, lab_link: bool = False) -> list[str]:
    """Capability categories the item claims, most specific first. Empty when it claims none.

    `lab_link` says the item points at an AI lab's own page, which supplies the actor.
    """
    if item_type in ("model", "release", "repo") or NOT_A_CLAIM.search(title):
        return []
    found = _match(title, None, lab_link)
    if found or item_type not in ("announcement", "paper"):
        return found
    allowed = IN_ABSTRACT if item_type == "paper" else IN_LAB_SUMMARY
    for sentence in sentences(summary)[:12]:
        if NOT_A_CLAIM.search(sentence) or (item_type == "paper" and not AI_DID_IT.search(sentence)):
            continue
        # A lab post's subject is often named only in its title.
        found = _match(sentence, allowed, item_type == "announcement" and bool(ACTOR.search(title)))
        if found:
            return found
    return []


# "Previous models could not do it", as the source states it.
NOT_BEFORE = _p(
    r"\b(previous|earlier|older|prior) (models?|systems?|versions?) (could not|couldn't|failed to|cannot)\b|"
    r"\bfirst (AI|model|LLM|system|agent)\b" + _C + r"{0,20}\bto\b"
)
MODEL_MENTION = _p(
    r"\b(GPT[- ]?\d[\w.]*( (Astra|Cyber|Sol))?|GPT-[A-Z]\w+|Claude (Opus|Sonnet|Haiku|Fable)?[ -]?\d[\w.]*|"
    r"(Opus|Sonnet) \d[\w.]*|Gemini \d[\d.]*( (Pro|Flash|Ultra|Nano|Deep Think))?|Astra [\d.]+|DeepSeek[- ][VR]\d[\w.]*|Qwen[ -]?\d[\w.]*|"
    r"Grok[ -]?\d[\w.]*|Kimi[ -]K\d[\w.]*|(?-i:Alpha[A-Z]\w+))\b"
)


def model_in(title: str, summary: str | None) -> str | None:
    """The model said to have done it. "Built a Kimi-K3 kernel" names what was worked on, not who."""
    if found := MODEL_MENTION.search(title):
        return found[0]
    for found in MODEL_MENTION.finditer(summary or ""):
        if not re.search(r"\b(a|an|for|on) $", (summary or "")[: found.start()], re.IGNORECASE):
            return found[0]
    return None
