"""Benchmark results and model comparison. No score exists here without a named source.

Rows are comparable only when the chosen results share every stated configuration field and
the same kind of reporter; otherwise the differences are listed.
"""

import json
import sqlite3

from server import clock, search
from server.errors import invalid, not_found
from server.ids import new_id
from server.intel.shapes import CONFIG_KEYS
from server.intel.urls import safe_canonical

EFFORT_ORDER = ["max", "xhigh", "high", "medium", "low", "minimal", "none", None]
CONFIG_LABELS = {k: k.replace("_", " ") for k in CONFIG_KEYS}


EPOCH = {
    "source_name": "Epoch AI",
    "licence": "CC BY 4.0",
    "licence_url": "https://creativecommons.org/licenses/by/4.0/",
    "source_url": "https://epoch.ai/benchmarks",
}


def attribution_of(dedupe_key: str | None, source_name: str, source_url: str) -> dict | None:
    """Credit owed for an imported score. Owner-entered scores carry their own source and no licence.

    Epoch's own evaluations are CC BY 4.0. Rows it collected from elsewhere keep the original
    reporter's credit and terms (https://epoch.ai/benchmarks/use-this-data).
    """
    if not (dedupe_key or "").startswith("epoch:"):
        return None
    if "_external." not in dedupe_key:
        return dict(EPOCH)
    original = source_name.split(", via ")[0]
    return {
        "source_name": f"{original}, compiled by Epoch AI",
        "licence": "CC BY 4.0 for Epoch AI's compilation; the original source keeps its own terms",
        "licence_url": EPOCH["licence_url"],
        "source_url": source_url,
    }


def attributions(conn: sqlite3.Connection, *, benchmark=None, model=None, reported_by=None) -> list[dict]:
    """Every distinct credit behind the results a response shows."""
    where, params = _filters(benchmark, model, reported_by)
    rows = conn.execute(
        f"SELECT dedupe_key, source_name, source_url FROM benchmark_results r{where} "
        "ORDER BY source_name, source_url",
        params,
    )
    return unique(attribution_of(*row) for row in rows)


def unique(found) -> list[dict]:
    credits: dict[tuple[str, str], dict] = {}
    for credit in found:
        if credit:
            credits.setdefault((credit["source_name"], credit["licence"]), credit)
    # The compiler is credited even when every row shown came from another reporter.
    if credits and ("Epoch AI", EPOCH["licence"]) not in credits:
        credits[("Epoch AI", EPOCH["licence"])] = dict(EPOCH)
    return list(credits.values())


def shape(row: sqlite3.Row) -> dict:
    config = json.loads(row["config_json"])
    keys = (
        "id", "benchmark_id", "model_id", "score", "unit", "reported_by", "source_url", "source_name",
        "retrieved_at", "evaluated_at", "contamination_warning", "notes",
    )  # fmt: skip
    return {
        **{k: row[k] for k in keys},
        "model_name": row["model_name"],
        "config": {key: config.get(key) for key in CONFIG_KEYS},
        "attribution": attribution_of(row["dedupe_key"], row["source_name"], row["source_url"]),
    }


SELECT = "SELECT r.*, m.name AS model_name FROM benchmark_results r JOIN models m ON m.id=r.model_id"


def benchmarks(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM benchmarks ORDER BY category, name")
    return [{**dict(r), "higher_is_better": bool(r["higher_is_better"])} for r in rows]


def results(conn, *, benchmark=None, model=None, reported_by=None, limit=500) -> list[dict]:
    return results_page(conn, benchmark=benchmark, model=model, reported_by=reported_by, limit=limit)[0]


def _filters(benchmark, model, reported_by) -> tuple[str, list]:
    where, params = [], []
    for column, value in (
        ("r.benchmark_id", benchmark),
        ("r.model_id", model),
        ("r.reported_by", reported_by),
    ):
        if value:
            where.append(f"{column}=?")
            params.append(value)
    return (f" WHERE {' AND '.join(where)}" if where else ""), params


def results_page(conn, *, benchmark=None, model=None, reported_by=None, limit=50, offset=0):
    clause, params = _filters(benchmark, model, reported_by)
    total = conn.execute(f"SELECT count(*) FROM benchmark_results r{clause}", params).fetchone()[0]
    rows = conn.execute(
        f"{SELECT}{clause} ORDER BY r.benchmark_id, coalesce(r.evaluated_at, r.retrieved_at) DESC, r.score DESC, r.id "
        "LIMIT ? OFFSET ?",
        (*params, limit, offset),
    )
    return [shape(r) for r in rows], total


def add_result(conn: sqlite3.Connection, body: dict) -> dict:
    """An owner-entered score. It must name its source."""
    bench = conn.execute("SELECT * FROM benchmarks WHERE id=?", (body["benchmark_id"],)).fetchone()
    if not bench:
        raise invalid("Choose a benchmark from the list.", benchmark_id="Unknown benchmark.")
    if not conn.execute("SELECT 1 FROM models WHERE id=?", (body["model_id"],)).fetchone():
        raise invalid("Choose a model from the list.", model_id="Unknown model.")
    url = safe_canonical(body["source_url"], upgrade_http=False)
    if not url:
        raise invalid("The source must be a public https link.", source_url="Use a public https link.")
    unit = body.get("unit") or bench["unit"]
    score = body["score"]
    if unit == "%" and not 0 <= score <= 100:
        raise invalid("A percentage score is between 0 and 100.", score="Use 0 to 100.")
    config = {k: v for k, v in (body.get("config") or {}).items() if k in CONFIG_KEYS and v not in (None, "")}
    unknown = set(body.get("config") or {}) - set(CONFIG_KEYS)
    if unknown:
        raise invalid("Unknown configuration fields.", config="Use: " + ", ".join(CONFIG_KEYS))
    now = clock.now_iso()
    result_id = new_id("bmr")
    conn.execute(
        "INSERT INTO benchmark_results(id, benchmark_id, model_id, score, unit, reported_by, source_url, "
        "source_name, retrieved_at, evaluated_at, config_json, contamination_warning, notes, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            result_id,
            bench["id"],
            body["model_id"],
            score,
            unit,
            body["reported_by"],
            url,
            body["source_name"],
            now,
            body.get("evaluated_at"),
            json.dumps(config),
            body.get("contamination_warning"),
            body.get("notes"),
            now,
        ),
    )
    row = conn.execute(f"{SELECT} WHERE r.id=?", (result_id,)).fetchone()
    search.upsert(
        conn,
        "benchmark",
        result_id,
        f"{bench['name']}: {row['model_name']}",
        body["source_name"],
        [bench["category"]],
        now[:10],
        search.route_for("benchmark", result_id),
    )
    return shape(row)


def _setting(result: dict) -> tuple:
    config = result["config"]
    return (config.get("benchmark_version"), config.get("reasoning_budget"), result["reported_by"])


def choose(candidates: dict[str, list[dict]]) -> dict[str, dict]:
    """One result per model: a setting every model shares if there is one, else each model's best."""
    present = {m: c for m, c in candidates.items() if c}
    if len(present) > 1:
        shared = set.intersection(*({_setting(r) for r in c} for c in present.values()))
        if shared:
            best = min(
                shared,
                key=lambda s: (
                    s[2] != "independent",
                    EFFORT_ORDER.index(s[1]) if s[1] in EFFORT_ORDER else len(EFFORT_ORDER),
                    str(s[0]),
                ),
            )
            return {
                m: max((r for r in c if _setting(r) == best), key=lambda r: r["score"])
                for m, c in present.items()
            }
    return {
        m: max(c, key=lambda r: (r["reported_by"] == "independent", r["score"])) for m, c in present.items()
    }


def differences(chosen: list[dict], names: dict[str, str]) -> list[str]:
    out = []
    if len(chosen) < 2:
        return out
    for key in CONFIG_KEYS:
        if key == "cost_basis":
            continue
        values = [r["config"].get(key) for r in chosen]
        if len({str(v) for v in values}) > 1:
            parts = [f"{names[r['model_id']]}: {r['config'].get(key) or 'not stated'}" for r in chosen]
            out.append(f"{CONFIG_LABELS[key].capitalize()} differs ({'; '.join(parts)})")
    if len({r["reported_by"] for r in chosen}) > 1:
        parts = [f"{names[r['model_id']]}: {r['reported_by']}" for r in chosen]
        out.append(f"Reporter differs ({'; '.join(parts)})")
    return out


def _derived(rows: list[dict], models: list[dict], facts: dict[str, dict]) -> list[dict]:
    out = []
    ids = [m["id"] for m in models]
    for row in rows:
        bench = row["benchmark"]
        scores = [c["result"]["score"] if c["result"] else None for c in row["cells"]]
        note = "" if row["comparable"] else " (configurations differ)"
        first = scores[0] if scores else None
        if first is not None and sum(s is not None for s in scores) > 1:
            unit = "percentage points" if bench["unit"] == "%" else bench["unit"]
            out.append(
                {
                    "label": f"{bench['name']}: change from {models[0]['name']}{note}",
                    "formula": f"score − score of {models[0]['name']}",
                    "values": [None if s is None else round(s - first, 2) for s in scores],
                    "unit": unit,
                }
            )
            if first:
                out.append(
                    {
                        "label": f"{bench['name']}: relative change from {models[0]['name']}{note}",
                        "formula": f"(score − score of {models[0]['name']}) ÷ score of {models[0]['name']} × 100",
                        "values": [
                            None if s is None else round((s - first) / first * 100, 1) for s in scores
                        ],
                        "unit": "% relative",
                    }
                )
        if not bench["higher_is_better"]:
            continue
        for key, label, formula, unit in (
            ("blended", "per dollar", "score ÷ ((3 × input price + output price) ÷ 4, USD per 1M tokens)",
             "points per USD"),
            ("ttft", "per second", "score ÷ seconds to first token", "points per second"),
        ):  # fmt: skip
            values = [
                round(s / facts[i][key], 2) if s is not None and facts[i].get(key) else None
                for i, s in zip(ids, scores, strict=True)
            ]
            if any(v is not None for v in values):
                out.append(
                    {
                        "label": f"{bench['name']} {label}{note}",
                        "formula": formula,
                        "values": values,
                        "unit": unit,
                    }
                )
    return out


def compare(conn: sqlite3.Connection, model_ids: list[str]) -> dict:
    ids = list(dict.fromkeys(i for i in model_ids if i))
    if not 1 <= len(ids) <= 6:
        raise invalid("Choose between 1 and 6 models to compare.", models="1 to 6 model ids.")
    models, facts = [], {}
    for model_id in ids:
        row = conn.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
        if not row:
            raise not_found("Model")
        models.append({"id": row["id"], "name": row["name"]})
        pricing, speed = json.loads(row["pricing_json"]), json.loads(row["speed_json"])
        inp, out = pricing.get("input_per_m"), pricing.get("output_per_m")
        facts[model_id] = {
            "blended": (3 * inp + out) / 4 if inp and out else None,
            "ttft": speed["ttft_ms"] / 1000 if speed.get("ttft_ms") else None,
        }
    names = {m["id"]: m["name"] for m in models}
    grouped: dict[str, dict[str, list[dict]]] = {}
    for model_id in ids:
        for result in results(conn, model=model_id, limit=2000):
            grouped.setdefault(result["benchmark_id"], {i: [] for i in ids})[model_id].append(result)
    rows, warnings, mixed_reporters = [], [], False
    for bench in benchmarks(conn):
        if bench["id"] not in grouped:
            continue
        chosen = choose(grouped[bench["id"]])
        picked = [chosen[i] for i in ids if i in chosen]
        found = differences(picked, names)
        missing = [names[i] for i in ids if i not in chosen]
        if missing:
            found.append("No result for " + ", ".join(missing))
        comparable = len(picked) > 1 and not differences(picked, names)
        mixed_reporters |= any(r["reported_by"] == "company" for r in picked)
        rows.append(
            {
                "benchmark": bench,
                "cells": [{"model_id": i, "result": chosen.get(i)} for i in ids],
                "comparable": comparable,
                "differences": found,
            }
        )
        if bench["contamination_note"]:
            warnings.append(f"{bench['name']}: {bench['contamination_note']}")
    if not rows:
        warnings.append("No attributed benchmark results are stored for these models.")
    if mixed_reporters:
        warnings.append("Some scores are reported by the model's developer, not independently tested.")
    if any(len(c) > 1 for per_model in grouped.values() for c in per_model.values()):
        warnings.append(
            "Where a model has several recorded settings, a shared setting is shown, otherwise its best score."
        )
    return {
        "models": models,
        "rows": rows,
        "derived": _derived(rows, models, facts),
        "warnings": warnings,
        "attributions": unique(c["result"]["attribution"] for r in rows for c in r["cells"] if c["result"]),
    }
