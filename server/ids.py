"""Time-sortable random identifiers."""

import itertools
import secrets
import time

_counter = itertools.count()


def new_id(prefix: str) -> str:
    millis = time.time_ns() // 1_000_000
    return f"{prefix}_{millis:011x}{next(_counter) % 0x10000:04x}{secrets.token_hex(4)}"
