"""Deterministic reading of one conversation (rules and examples: docs/analysis-rules.md).

The owner's words and the AI's words are kept strictly apart. An AI explanation is never
evidence that the owner understands something. Every finding names the rule that fired in
`basis` ("rule.id: detail") and cites turn indexes. Precision is preferred over recall.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from server import taxonomy

_I = re.IGNORECASE


def _rx(pattern: str) -> re.Pattern:
    return re.compile(pattern, _I)


_LEAD = r"^(?:(?:so|and|but|also|ok|okay|then|now|hey|hi|great|thanks|cool|alright|right)[,!.: ]+)*"

_QUESTION_START = _rx(
    _LEAD + r"(?:how (?:do|does|can|should|would|is|are|to|much|many)|what(?:'s| is| are| does| do| exactly)|"
    r"why (?:is|are|does|do|would|can)|explain\b|tell me\b|define\b|walk me through|help me understand|"
    r"can you explain|could you explain|i(?:'m| am) wondering|i want to (?:know|understand))"
)
_REQUEST = _rx(
    _LEAD + r"(?:please\s+|(?:can|could|would|will) you\s+(?:please\s+)?|i (?:need|want) you to\s+|"
    r"help me\s+(?:to\s+)?|go ahead and\s+)?"
    r"(?P<verb>write|implement|build|create|generate|code|refactor|fix|debug|troubleshoot|research|"
    r"investigate|find|compare|survey|summari[sz]e|plan|design|draft|review|rewrite|set up|make|add|"
    r"update|convert|optimi[sz]e|prepare|produce|give me|suggest|recommend|list)\b(?P<object>.*)$"
)
# "Build failed", "Plan is to…", "Update: …" report something; they hand nothing to the AI.
_NOT_A_TASK = _rx(
    r"^\s*(?::|-?wise\b|of\b|(?:is|was|failed|fails|succeeded|passed|broke|applied|done|worked)\b|sense\b|sure\b|"
    r"me understand\b|(?:me )?(?:an? )?(?:explanation|example|intuition)\b)"
)
_WRITING = _rx(
    r"\b(?:e-?mail|blog|post|article|readme|docs?|documentation|message|tweet|proposal|pitch|letter|report|copy)\b"
)
_CODING = _rx(
    r"\b(?:script|code|function|class|module|endpoint|api|tests?|dockerfile|yaml|config|query|sql|component|"
    r"page|app|tool|pipeline|harness|server|client|regex|kernel|parser|cli|wrapper|benchmark(?:er|ing)?)\b"
)
_PLANNING = _rx(r"\b(?:plan|roadmap|schedule|architecture|strategy|design|milestones|steps to)\b")
_ERRORISH = _rx(r"\b(?:error|exception|traceback|crash|bug|failing|fails|oom|out of memory|segfault)\b")

_DECISION = _rx(
    r"(?:\b(?:i|we)(?:'ve| have)? (?:decided|chosen|chose|settled on|picked)\b|"
    r"\b(?:i|we)(?:'m| am|'re| are) (?:going with|going to (?:use|go with)|switching to|sticking with)\b|"
    r"\b(?:i|we)(?:'ll| will) (?:go with|use|switch to|stick with|pick)\b|"
    r"^(?:so |ok |okay )?(?:let's|let us) (?:go with|use|switch to|stick with)\b|\bdecided to\b)"
)
_SUGGESTS = _rx(
    r"\b(?:recommend|suggest|you should|you could|go with|start with|i(?:'d| would) (?:use|pick|choose))\b"
)

_CONFUSION = _rx(
    r"\b(?:i (?:still )?(?:don'?t|do not|can'?t|cannot) (?:quite |really |fully )?"
    r"(?:understand|get it|get why|get how|follow|see why|see how|wrap my head)|"
    r"i(?:'m| am) (?:still |so |a bit |really )?(?:confused|lost|struggling)|"
    r"(?:this|that|it) (?:is |still )?(?:confuses me|confusing)|(?:doesn'?t|does not) make (?:any )?sense|"
    r"(?:not (?:quite )?clear|still unclear) to me|i keep (?:forgetting|mixing)|i always (?:forget|mix)|"
    r"explain (?:it|that|this) (?:to me )?again|"
    r"can you (?:re-?explain|explain (?:it|that|this) (?:again|differently|more simply))|i forgot how)\b"
)
_BELIEF = _rx(
    r"(?:\b(?:i think|i thought|i assume|i assumed|i believe|my understanding|as i understand|"
    r"if i understand|so basically|that means)\b|^so\b[^?]*$|(?:right|correct|isn't it|no)\s*\?\s*$)"
)
_CORRECTION = _rx(
    r"^\W*(?:not (?:quite|exactly|really|necessarily)\b|"
    r"that(?:'s| is) (?:not (?:quite |entirely |exactly )?(?:right|correct|true|accurate|how)|incorrect|"
    r"a (?:common )?(?:misconception|mix-?up))|that (?:isn't|is not) (?:quite )?(?:right|correct|true|how)|"
    r"actually,?\s+(?!(?:yes\b|you(?:'re| are) right|that(?:'s| is) (?:a )?(?:great|good|right|correct|true|"
    r"exactly)))|incorrect\b|(?:small|one|a quick|a) correction\b|it(?:'s| is) (?:actually )?the "
    r"(?:other way|opposite)|there(?:'s| is) a misconception)"
)
_CORRECTION_LATER = _rx(
    r"\b(?:common misconception|that(?:'s| is) not (?:quite )?(?:right|correct|true|how))\b"
)
_FLAT_NO = _rx(r"^\W*no[,.]\s")

_USAGE = _rx(
    r"\b(?:i|we)(?:'ve| have|'m| am|'re| are)?\s+(?:already |just |also |then |currently )?"
    r"(?:use|used|using|run(?! into)|running(?! into)|ran(?! into)|deploy|deployed|deploying|built|building|implemented|tuned|enabled|"
    r"measured|benchmarked|trained|fine-?tuned|quanti[sz]ed|configured|wrote|switched|tested|profiled|served|"
    r"serving)\b"
)
_IDEA = _rx(
    r"(?:^idea\s*:|\bi (?:have|had) an idea\b|\bwhat if (?:we|i) (?:build|built|made|make|add(?:ed)?|tr(?:y|ied)|offer(?:ed)?|"
    r"turn(?:ed)?|created?)\b|\b(?:we|i) could (?:build|make|try|add)\b|"
    r"\bit would be (?:cool|great|useful) (?:to|if)\b|\bmaybe (?:we|i) (?:could|should) (?:build|make|add)\b)"
)
_RESEARCHING = _rx(
    r"\bi(?:'m| am| have been|'ve been) (?:researching|looking into|reading (?:about|up)|comparing|"
    r"evaluating|investigating)\b"
)
_HEDGE = _rx(
    r"\b(?:i(?:'m| am) not (?:sure|certain)|i don'?t (?:know|have (?:reliable |public )?(?:information|data))|"
    r"i (?:can't|cannot) (?:determine|verify|tell|confirm)|there(?:'s| is) no (?:public|reliable) "
    r"(?:information|data|figure)|(?:isn't|is not|hasn't been|has not been) (?:publicly )?(?:documented|"
    r"disclosed|published)|hard to say without)\b"
)
_INSIGHT = _rx(
    r"\b(?:i (?:figured (?:it |this |that )?out|worked (?:it |this )?out|reali[sz]ed|discovered|solved|"
    r"found (?:that|out)|managed to (?:get|fix|make)|fixed (?:it|this|the)|measured)|turns out|"
    r"my (?:own )?(?:tests?|benchmarks?|measurements?) (?:show|shows|showed))\b"
)
_CREDITS_AI = _rx(
    r"\b(?:you were right|you(?:'re| are) right|as you (?:said|suggested)|you said|thanks to you|your fix)\b"
)
_ACK = _rx(
    r"^\W*(?:(?:ok|okay|thanks|thank you|thx|great|perfect|awesome|nice|cool|got it|sounds good|will do|done|"
    r"that works|makes sense|understood|good|super|brilliant|sure|excellent|amazing|helpful)"
    r"(?: so much| a lot| very much| that'?s (?:great|helpful|perfect))?[\s,.!…:)👍🙏]*){1,4}"
    r"(?:i(?:'ll| will) (?:do|use|try|run) (?:that|it|this))?[\s.!👍🙏]*$"
)
_DOUBT = _rx(
    r"\b(?:are you sure|is that (?:really |actually )?(?:right|correct|true|the case)|"
    r"i(?:'m| am) not (?:sure|convinced) (?:about )?(?:that|this)|i don'?t (?:think (?:so|that|this)|agree)|"
    r"i disagree|you(?:'re| are) wrong|that(?:'s| is| seems| sounds| looks) (?:wrong|off|odd|incorrect)|"
    r"that doesn'?t (?:seem|sound|look)|but (?:isn'?t|doesn'?t|won'?t|wouldn'?t|what about|why not)|"
    r"why not just|wouldn'?t that|doesn'?t that (?:mean|break))\b"
)
_VERIFIED = _rx(
    r"(?:\bi (?:just )?(?:tested|checked|verified|confirmed|ran|tried|measured|benchmarked)\b[^.?!]*"
    r"\b(?:it|that|this|your|the (?:script|code|command|numbers))\b|"
    r"\bi (?:checked|read) the (?:docs|documentation|source|code|paper)\b|"
    r"\bit works as you (?:said|described)\b|\byour (?:numbers|script|suggestion|fix) (?:checks? out|works)\b)"
)
_FOLLOW_UP = _rx(
    r"(?:\bi(?:'ll| will| need to| should| have to| must| plan to| am going to|'m going to) (?:also )?"
    r"(?:try|test|check|read|look (?:into|at)|benchmark|measure|fix|add|implement|come back|verify|profile|"
    r"run|study|explore)\b|^(?:todo|to-do|next step)\s*:|\bremind me to\b)"
)
_PROBLEM = _rx(
    r"\b(?:error|exception|traceback|crash(?:es|ed|ing)?|fail(?:s|ed|ing)?|not working|doesn'?t work|broken|"
    r"bug|stuck|out of memory|oom|hangs|timed out|segfault)\b"
)
_MINE = _rx(r"\b(?:i|my|our|we|it|the)\b")
_SOLVED = _rx(
    r"\b(?:that (?:fixed|solved) it|it(?:'s| is) (?:fixed|working now|solved)|it works now|fixed it|"
    r"solved it|works now|that worked)\b"
)

# A concept is new only when the AI explains it or you then ask what it is (docs/analysis-rules.md).
_CLOSER = r"^[\"'”’*_`\]]*(?:\s*\([^)]{0,60}\))?"
_NAMED_BEFORE = _rx(r"\b(?:called|known as|termed|referred to as)\s+(?:an?\s+|the\s+)?[\"'“‘*_`]*$")
_DEFINED_AFTER = _rx(
    _CLOSER + r"(?:\s+(?:is|are)\s+(?:basically\s+|essentially\s+|simply\s+|just\s+)?(?:an?|the|when|how)\s"
    r"|\s+(?:means|refers to|stands for|works by|is short for|describes)\b"
    r"|\s*,\s+(?:which|where)\s+(?:is|are|means|refers|works|lets|allows|stores|splits|keeps|groups|reuses|"
    r"computes|predicts|picks|proposes|checks|processes|trains|compresses|measures|replaces|shares|caches|"
    r"divides|combines)\b"
    r"|\s*\((?:an?\s|the\s|i\.e\.|that is\b)"
    r"|\s*[:—–]\s+(?:an?|the)\s)"
)
# "The acceptance rule keeps …": the concept is the subject of a sentence saying what it does.
_SUBJECT_LEAD = _rx(r"^[\"'“‘*_`\s]*(?:(?:the|an?)\s+)?[\"'“‘*_`]*$")
_DOES = _rx(
    _CLOSER + r"\s+(?:keeps|stores|splits|lets|allows|reuses|groups|computes|predicts|proposes|picks|"
    r"compresses|replaces|shares|divides|combines|uses|works)\b"
)
_ASK_WHAT = _rx(
    r"(?:\b(?:what(?:'s|’s| is| are| exactly is| exactly are| do you mean by)|meaning of|explain(?: what)?)|^)"
    r"\s*(?:an?\s+|the\s+|this\s+|that\s+|these\s+|those\s+)?[\"'“‘*_`]*$"
)
_ASK_WHAT_END = _rx(
    r"^[\"'”’*_`]*(?:\s+(?:exactly|actually|here|again|is|are|to me|in simple terms|in this context|used for))?"
    r"\s*(?:[?.!,;]|$)"
)
_ASK_HOW = _rx(r"\b(?:what does|what do|how does|how do)\s+(?:an?\s+|the\s+|this\s+|that\s+)?[\"'“‘*_`]*$")
_ASK_HOW_END = _rx(r"^[\"'”’*_`]*\s+(?:actually\s+|really\s+|exactly\s+)?(?:mean|work|do)\b")
# "How does X work?" asks what it is; "How does X work in vLLM?" asks about that setup.
_ASK_HOW_BARE = _rx(
    _ASK_HOW_END.pattern
    + r"(?:\s+(?:exactly|actually|again|in simple terms|in this context))?\s*(?:[?.!,;]|$)"
)

# A longer message is probably pasted material, so first-person claims in it are not read.
PASTE_LIMIT = 2500

_STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "explain",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "my",
        "of",
        "on",
        "or",
        "please",
        "should",
        "so",
        "tell",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "this",
        "those",
        "to",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "about",
        "again",
        "actually",
        "also",
        "exactly",
        "just",
        "really",
        "some",
        "any",
        "no",
        "not",
    ]
)


@dataclass
class History:
    """What Richard already holds, from earlier conversations and records."""

    questions: list[dict] = field(default_factory=list)  # {title, day, text}
    known_concepts: set[str] = field(default_factory=set)
    prompts: list[dict] = field(default_factory=list)  # {title, origin, model, text}
    answers: list[dict] = field(default_factory=list)  # {title, origin, model, text}
    projects: list[dict] = field(default_factory=list)  # {id, name, repos}
    _index: dict = field(default_factory=dict, repr=False)

    def overlapping(self, name: str, keys: frozenset, keyer) -> tuple[Counter, list[int]]:
        """(entry position -> keys shared with `keys`, key count per entry) for one list above.

        The index grows with the list, so a large batch is never compared pair by pair.
        """
        entries = getattr(self, name)
        index = self._index.setdefault(name, ({}, []))
        where, sizes = index
        for position in range(len(sizes), len(entries)):
            own = keyer(entries[position]["text"])
            sizes.append(len(own))
            for key in own:
                where.setdefault(key, []).append(position)
        shared: Counter = Counter()
        for key in keys:
            shared.update(where.get(key, ()))
        return shared, sizes


@dataclass
class Result:
    findings: list[dict]
    subject: str | None
    concepts: list[str]
    problems: list[dict]


def clip(text: str, limit: int = 300) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def own_words(text: str) -> str:
    """A user message without code blocks and quoted lines."""
    text = re.sub(r"```.*?(?:```|\Z)", "\n", text, flags=re.DOTALL)
    return "\n".join(line for line in text.split("\n") if not line.lstrip().startswith(">"))


def sentences(text: str) -> list[str]:
    out = []
    for piece in re.split(r"(?<=[.?!])\s+|\n+", own_words(text)):
        piece = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", piece).strip()
        if 2 < len(piece) <= 600:
            out.append(piece)
    return out


def tokens(text: str) -> frozenset[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return frozenset(
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
        for w in words
        if w not in _STOP
    )


def similar(a: str, b: str) -> bool:
    """Two wordings of one question: most content words shared."""
    first, second = tokens(a), tokens(b)
    if len(first) < 2 or len(second) < 2:
        return False
    overlap = len(first & second) / len(first | second)
    if overlap >= 0.6:
        return True
    matched = set(taxonomy.match(a))
    return overlap >= 0.5 and bool(matched) and matched == set(taxonomy.match(b))


def shingles(text: str, size: int = 6) -> frozenset[tuple[str, ...]]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return frozenset(tuple(words[i : i + size]) for i in range(max(0, len(words) - size + 1)))


def classify_request(sentence: str, context: str = "") -> str | None:
    """The `Delegation` kind when the sentence hands a task to the AI, else None."""
    match = _REQUEST.match(sentence)
    if not match or _NOT_A_TASK.match(match["object"]):
        return None
    verb, rest = match["verb"].lower(), match["object"]
    if verb in ("fix", "debug", "troubleshoot"):
        return "debugging"
    if verb in ("find", "investigate") and _ERRORISH.search(rest + " " + context):
        return "debugging"
    if verb in ("write", "draft", "rewrite", "prepare", "summarise", "summarize") and _WRITING.search(rest):
        return "writing"
    if verb in ("research", "investigate", "compare", "survey", "find", "recommend", "suggest", "list"):
        return "research"
    if verb in ("plan", "design") or (_PLANNING.search(rest) and not _CODING.search(rest)):
        return "planning"
    if _CODING.search(rest) or verb in ("code", "refactor", "implement"):
        return "coding"
    return "other"


def is_question(sentence: str) -> bool:
    if sentence.endswith("!"):
        return False
    return sentence.endswith("?") or bool(_QUESTION_START.match(sentence))


class _Collector:
    def __init__(self) -> None:
        self.items: list[dict] = []
        self.count: Counter = Counter()
        self.seen: set = set()

    def add(self, kind, text, turns, confidence, basis, concept=None, delegation=None) -> None:
        key = (kind, concept, tuple(sorted(set(turns))), clip(text).lower())
        if key in self.seen or self.count[kind] >= 40:
            return
        self.seen.add(key)
        self.count[kind] += 1
        self.items.append(
            {
                "kind": kind,
                "text": clip(text),
                "concept_slug": concept,
                "turn_idxs": sorted(set(turns)),
                "confidence": confidence,
                "basis": basis,
                "delegation": delegation,
            }
        )


def analyse(
    turns: list[dict],
    history: History,
    *,
    origin: str = "unknown",
    model: str | None = None,
    matcher: taxonomy.Matcher | None = None,
    names: dict[str, str] | None = None,
) -> Result:
    matcher = matcher or taxonomy.matcher()
    if names is None:
        names = {c["slug"]: c["name"] for c in taxonomy.concepts()}
    out = _Collector()
    found = out.add
    problems: list[dict] = []

    pasted = _prompt_transfers(turns, history, origin, model, found)

    # Concepts per turn, split by speaker.
    by_user: dict[str, list[int]] = {}
    by_ai: dict[str, list[int]] = {}
    weights: Counter = Counter()
    order: dict[str, int] = {}
    for turn in turns:
        mine = turn["role"] == "user"
        text = own_words(turn["text"]) if mine else turn["text"]
        if turn["idx"] in pasted:
            mine = False  # a pasted answer is not the owner's wording
        hits = matcher.find(text)
        for slug in hits:
            order.setdefault(slug, len(order))
            bucket = by_user if mine else by_ai
            if turn["idx"] not in bucket.setdefault(slug, []):
                bucket[slug].append(turn["idx"])
            weights[slug] += 2 if mine else 1

    questions: list[tuple[int, str, str | None]] = []  # (turn, sentence, concept)
    unsure: set[str] = set()  # concepts the owner asked about, doubted or got wrong here
    usage: list[tuple[int, str, list[str]]] = []
    previous_ai: dict | None = None
    previous_user_concepts: list[str] = []

    for position, turn in enumerate(turns):
        if turn["role"] == "assistant":
            previous_ai = turn
            continue
        if turn["role"] != "user" or turn["idx"] in pasted:
            continue
        idx = turn["idx"]
        following = turns[position + 1] if position + 1 < len(turns) else None
        answer = following if following and following["role"] == "assistant" else None
        parts = sentences(turn["text"])
        turn_concepts: list[str] = []
        pasted_material = len(own_words(turn["text"])) > PASTE_LIMIT

        if previous_ai and _ACK.match(turn["text"].strip()) and _substantive(previous_ai["text"]):
            found(
                "accepted_without_question",
                previous_ai["text"].strip().split("\n")[0],
                [previous_ai["idx"], idx],
                "medium",
                "accepted: a substantial AI answer was followed only by an acknowledgement",
            )

        for sentence in parts:
            concepts = matcher.match(sentence)
            turn_concepts += concepts
            concept = concepts[0] if concepts else None
            delegation = classify_request(sentence, turn["text"])
            asked = not delegation and is_question(sentence)
            confused = bool(_CONFUSION.search(sentence))

            if delegation:
                found(
                    "delegated_task",
                    sentence,
                    [idx],
                    "high" if delegation != "other" else "medium",
                    f"delegated.{delegation}: you asked the AI to do this",
                    concept,
                    delegation,
                )
            # "Is that right?" only asks for confirmation: it is not a question worth tracking.
            if asked and not _IDEA.search(sentence) and (concept or len(tokens(sentence)) >= 2):
                questions.append((idx, sentence, concept))
                unsure.update(concepts)
                found(
                    "question",
                    sentence,
                    [idx],
                    "high" if sentence.endswith("?") else "medium",
                    "question: your sentence asks for information",
                    concept,
                )
            if confused:
                context = concept or next(
                    iter(matcher.match(previous_ai["text"]) if previous_ai else previous_user_concepts), None
                )
                if context:
                    unsure.add(context)
                found(
                    "struggle",
                    sentence,
                    [idx],
                    "high" if concept else "medium" if context else "low",
                    "struggle.confusion: you said this was not clear",
                    context,
                )
            if previous_ai:
                if _DOUBT.search(sentence):
                    found(
                        "questioned_suggestion",
                        sentence,
                        [previous_ai["idx"], idx],
                        "high",
                        "questioned: you pushed back on the previous answer",
                        concept,
                    )
                if _VERIFIED.search(sentence) and not asked:
                    found(
                        "verified_suggestion",
                        sentence,
                        [previous_ai["idx"], idx],
                        "high",
                        "verified: you say you checked the AI's answer",
                        concept,
                    )
            if _IDEA.search(sentence):
                found("idea", sentence, [idx], "medium", "idea: worded as an idea", concept)
            if asked or delegation or pasted_material:
                continue

            if _DECISION.search(sentence) and not re.match(r"(?i)\s*(?:if|should)\b", sentence):
                after = (
                    previous_ai
                    and _SUGGESTS.search(previous_ai["text"])
                    and (
                        set(concepts) & set(matcher.match(previous_ai["text"]))
                        or len(tokens(sentence) & tokens(previous_ai["text"])) >= 2
                    )
                )
                found(
                    "decision",
                    sentence,
                    [previous_ai["idx"], idx] if after else [idx],
                    "high",
                    "decision.after-suggestion: decided after an AI recommendation"
                    if after
                    else "decision.own: you stated a decision",
                    concept,
                )
            if _FOLLOW_UP.search(sentence):
                found("follow_up", sentence, [idx], "medium", "follow-up: you said you will do this", concept)
            if _RESEARCHING.search(sentence):
                found(
                    "research",
                    sentence,
                    [idx],
                    "high",
                    "research.stated: you said you are looking into it",
                    concept,
                )
            if _INSIGHT.search(sentence) and not _CREDITS_AI.search(sentence) and not confused:
                found(
                    "independent_insight",
                    sentence,
                    [idx],
                    "medium",
                    "insight: you report working this out or measuring it yourself",
                    concept,
                )
            if concepts and _USAGE.search(sentence) and not confused and not _BELIEF.search(sentence):
                usage.append((idx, sentence, concepts[:3]))
            if _PROBLEM.search(sentence) and _MINE.search(sentence) and not _SOLVED.search(sentence):
                problems.append(
                    {"text": clip(sentence, 200), "turn_idx": idx, "solved": False, "concepts": concepts}
                )
            if _SOLVED.search(sentence):
                for problem in problems:
                    problem["solved"] = True

        if answer:
            claim = _misunderstanding(parts, answer["text"], matcher)
            if claim:
                sentence, concept, confidence = claim
                if concept:
                    unsure.add(concept)
                found(
                    "misunderstanding",
                    sentence,
                    [idx, answer["idx"]],
                    confidence,
                    "misunderstanding: your statement was followed by an AI correction",
                    concept,
                )
        previous_user_concepts = turn_concepts

    _questions(turns, questions, history, found)

    for idx, sentence, concepts in usage:
        for concept in concepts:
            if concept not in unsure:
                found(
                    "familiar_concept",
                    sentence,
                    [idx],
                    "medium",
                    "familiar: you described using it, without asking what it is",
                    concept,
                )

    ranked = sorted(weights, key=lambda s: (-weights[s], order[s]))
    for slug in ranked:
        mine, theirs = by_user.get(slug, []), by_ai.get(slug, [])
        if not mine:
            basis = "mention.ai: only in AI or unlabelled messages"
        else:
            basis = "mention.you: in your messages" + (" and AI messages" if theirs else "")
        found(
            "concept_mention", names.get(slug, slug), mine + theirs, "high" if mine else "medium", basis, slug
        )

    for slug, idxs, confidence, basis in _new_concepts(turns, ranked, by_user, by_ai, history, matcher):
        found("new_concept", names.get(slug, slug), idxs, confidence, basis, slug)

    for slug in [s for s in ranked if len(set(by_user.get(s, []) + by_ai.get(s, []))) >= 2][:4]:
        found(
            "topic",
            names.get(slug, slug),
            by_user.get(slug, []) + by_ai.get(slug, []),
            "high",
            "topic: discussed across several messages",
            slug,
        )

    _projects(turns, history, found)

    domains: Counter = Counter()
    for slug, weight in weights.items():
        concept_domain = matcher.domains.get(slug)
        if concept_domain:
            domains[concept_domain] += weight
    subject = domains.most_common(1)[0][0] if domains else None
    return Result(out.items, subject, ranked, problems[:10])


def _defines(sentence: str, start: int, end: int) -> bool:
    before, after = sentence[:start], sentence[end:]
    return bool(
        _NAMED_BEFORE.search(before)
        or _DEFINED_AFTER.match(after)
        or (_SUBJECT_LEAD.match(before) and _DOES.match(after))
    )


def _asks_about(sentence: str, start: int, end: int) -> bool:
    before, after = sentence[:start], sentence[end:]
    if _ASK_HOW.search(before) and _ASK_HOW_END.match(after):
        return True
    if not _ASK_WHAT.search(before) or not _ASK_WHAT_END.match(after):
        return False
    return bool(before.strip()) or sentence.rstrip().endswith("?")  # "Paged attention?" alone


def asks_what(text: str, slug: str, matcher) -> bool:
    """Whether a question shows that a concept itself is not known (used for gaps)."""
    return any(
        found == slug
        and (
            _ASK_HOW_BARE.match(text[end:])
            if _ASK_HOW.search(text[:start])
            else _asks_about(text, start, end)
        )
        for found, start, end in matcher.locate(text)
    )


def _new_concepts(turns, ranked, by_user, by_ai, history: History, matcher):
    """(slug, turn indexes, confidence, basis) for concepts the AI really introduced to you.

    All of: no earlier record; you did not use it first here; the AI explains it, or you then ask
    what it is. Core maths and engineering basics count only when you ask.
    """
    candidates = {}
    for slug in ranked:
        theirs = [i for i in by_ai.get(slug, []) if turns[i]["role"] == "assistant"]
        if (
            theirs
            and slug not in history.known_concepts
            and (slug not in by_user or theirs[0] < min(by_user[slug]))
        ):
            candidates[slug] = theirs[0]
    if not candidates:
        return []
    explained: dict[str, int] = {}
    asked: dict[str, int] = {}
    for turn in turns:
        if turn["role"] not in ("assistant", "user"):
            continue
        for sentence in sentences(turn["text"]):
            for slug, start, end in matcher.locate(sentence):
                if slug not in candidates:
                    continue
                if turn["role"] == "assistant":
                    if not sentence.endswith("?") and _defines(sentence, start, end):
                        explained.setdefault(slug, turn["idx"])
                elif turn["idx"] > candidates[slug] and _asks_about(sentence, start, end):
                    asked.setdefault(slug, turn["idx"])
    out = []
    for slug, first in candidates.items():
        if slug in asked:
            basis = "new-concept.asked: the AI brought it up and you then asked what it is"
            out.append((slug, [first, asked[slug]], "medium", basis))
        elif slug in explained and slug not in matcher.basics:
            basis = "new-concept.explained: the AI explained it and there is no earlier record of it"
            out.append((slug, [explained[slug]], "low", basis))
    return out[:8]


def _substantive(text: str) -> bool:
    return len(text) >= 400 or "```" in text


def _misunderstanding(parts: list[str], answer: str, matcher) -> tuple[str, str | None, str] | None:
    head = answer.strip()[:300]
    corrected = bool(_CORRECTION.match(head) or _CORRECTION_LATER.search(head))
    belief = next(
        (s for s in parts if _BELIEF.search(s) and not _QUESTION_START.match(s) and not classify_request(s)),
        None,
    )
    if belief and not (corrected or _FLAT_NO.match(head)):
        return None
    if belief:
        # "… is that right?" often follows the claim in its own sentence.
        claim = belief
        if len(tokens(claim)) < 4:
            earlier = parts[: parts.index(belief)]
            claim = next((s for s in reversed(earlier) if not is_question(s)), belief)
        concepts = matcher.match(claim) or matcher.match(" ".join(parts))
        return claim, concepts[0] if concepts else None, "high"
    if not corrected:
        return None
    for sentence in parts:
        concepts = matcher.match(sentence)
        if concepts and not is_question(sentence) and not classify_request(sentence):
            return sentence, concepts[0], "medium"
    return None


def _questions(turns, questions, history: History, found) -> None:
    """Repeated and unanswered questions, plus research bursts."""
    positions = {turn["idx"]: n for n, turn in enumerate(turns)}
    for number, (idx, sentence, concept) in enumerate(questions):
        shared, _ = history.overlapping("questions", tokens(sentence), tokens)
        earlier = next(
            (
                history.questions[i]
                for i in sorted(shared)
                if shared[i] >= 2 and similar(sentence, history.questions[i]["text"])
            ),
            None,
        )
        if earlier:
            found(
                "repeated_question",
                sentence,
                [idx],
                "high",
                f"repeated.across: asked before in “{clip(earlier['title'], 60)}” on {earlier['day']}",
                concept,
            )
        else:
            # ponytail: only the last 200 questions of one conversation are compared.
            recent = questions[max(0, number - 200) : number]
            here = next((q for q in recent if q[0] != idx and similar(sentence, q[1])), None)
            if here:
                found(
                    "repeated_question",
                    sentence,
                    [here[0], idx],
                    "high",
                    "repeated.within: asked twice in this conversation",
                    concept,
                )
                found(
                    "struggle",
                    sentence,
                    [here[0], idx],
                    "medium",
                    "struggle.repeat: the same question came up again",
                    concept,
                )
        position = positions[idx]
        after = turns[position + 1] if position + 1 < len(turns) else None
        if after is None or after["role"] == "user":
            found(
                "unanswered_question", sentence, [idx], "high", "unanswered.silent: no reply follows", concept
            )
        elif after["role"] == "assistant" and _HEDGE.search(after["text"][:600]):
            found(
                "unanswered_question",
                sentence,
                [idx, after["idx"]],
                "medium",
                "unanswered.hedged: the reply says it could not answer",
                concept,
            )
    by_concept: dict[str, list[int]] = {}
    for idx, _, concept in questions:
        if concept:
            by_concept.setdefault(concept, []).append(idx)
    for concept, idxs in by_concept.items():
        if len(set(idxs)) >= 3:
            found(
                "research",
                f"{len(idxs)} questions in a row on one subject",
                idxs,
                "medium",
                "research.questions: three or more of your messages asked about it",
                concept,
            )


def _projects(turns, history: History, found) -> None:
    for project in history.projects:
        patterns = [
            rf"(?<![A-Za-z0-9]){re.escape(n)}(?![A-Za-z0-9])"
            for n in [project["name"], *project["repos"]]
            if len(n) >= 3
        ]
        if not patterns:
            continue
        rx = re.compile("|".join(patterns), _I)
        idxs = [t["idx"] for t in turns if rx.search(t["text"])]
        if idxs:
            found("project", project["name"], idxs, "high", f"project.known: {project['id']}")
    known = {r.lower() for p in history.projects for r in p["repos"]}
    for turn in turns:
        if turn["role"] != "user":
            continue
        for repo in re.findall(r"github\.com/([A-Za-z0-9_-]+/[A-Za-z0-9_.-]+)", own_words(turn["text"])):
            repo = repo.removesuffix(".git").rstrip(".")
            if repo.lower() not in known:
                found("project", repo, [turn["idx"]], "medium", "project.repo: a repository link you shared")


def _prompt_transfers(turns, history: History, origin: str, model: str | None, found) -> set[int]:
    """Prompts or answers carried between models. Returns turns that are pasted AI text."""
    pasted: set[int] = set()

    def elsewhere(entry) -> bool:
        if entry["origin"] != origin:
            return True
        return bool(model and entry.get("model") and entry["model"] != model)

    for turn in turns:
        if turn["role"] != "user":
            continue
        words = re.findall(r"[a-z0-9]+", turn["text"].lower())
        if len(words) < 15:
            continue
        mine = shingles(turn["text"])
        shared, sizes = history.overlapping("prompts", mine, shingles)
        for i in sorted(shared):
            earlier = history.prompts[i]
            if elsewhere(earlier) and shared[i] / (len(mine) + sizes[i] - shared[i]) >= 0.7:
                found(
                    "prompt_transfer",
                    f"Same prompt as in “{clip(earlier['title'], 60)}” ({earlier['origin']})",
                    [turn["idx"]],
                    "high",
                    f"transfer.prompt: from {earlier['origin']}",
                )
                break
        shared, _ = history.overlapping("answers", mine, shingles)
        for i in sorted(shared):
            earlier = history.answers[i]
            if elsewhere(earlier) and shared[i] >= 20 and shared[i] / len(mine) >= 0.5:
                pasted.add(turn["idx"])
                found(
                    "prompt_transfer",
                    f"Pasted an answer from “{clip(earlier['title'], 60)}” ({earlier['origin']})",
                    [turn["idx"]],
                    "medium",
                    f"transfer.answer: from {earlier['origin']}",
                )
                break
    return pasted
