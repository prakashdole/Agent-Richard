"""The owner's X watch list and the search queries built from it (decision D17).

Handles come from the owner's earlier repository prakashdole/Agent-Richard,
`config/sources.yaml`, list `x_twitter` (branch master). No other list from that file is used.
"""

from math import ceil

TOPIC_QUERY = '(vLLM OR SGLang OR "speculative decoding" OR "KV cache") lang:en -is:retweet'
QUERY_LIMIT = 480
MAX_QUERIES = 3

HANDLES = (  # noqa: SIM905 — one readable list
    "_catwu jeremyphoward lilianweng rasbt llama_index StanfordAILab DeepLearningAI stanfordnlp "
    "DailyDoseOfDS_ cjzafir DataChaz minchoi _avichawla LLMJunky thsottiaux trq212 rohit4verse "
    "akshay_pachaar ClementDelange sharbel mattshumer_ steipete alexalbert__ bcherny TheRundownAI "
    "mreflow dair_ai ylecun AndrewYNg claudeai huggingface AnthropicAI karpathy"
).split()


def _query(handles: list[str]) -> str:
    return "(" + " OR ".join(f"from:{handle}" for handle in handles) + ") -is:retweet"


def account_queries(handles: list[str], limit: int = QUERY_LIMIT) -> list[str]:
    """The fewest evenly sized `from:` queries, each within the limit, naming every handle once."""
    for parts in range(1, len(handles) + 1):
        size = ceil(len(handles) / parts)
        queries = [_query(handles[start : start + size]) for start in range(0, len(handles), size)]
        if all(len(query) <= limit for query in queries):
            return queries
    return []


def default_queries() -> list[str]:
    return [TOPIC_QUERY, *account_queries(HANDLES)][:MAX_QUERIES]
