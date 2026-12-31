"""`uv run python -m server.intel.smoke`: read each enabled keyless source once, live.

Everything is stored in a throwaway data directory, so the owner's data is never touched.
Sources that need a key, are off, or are not configured are listed and skipped.
Options: source ids to limit the run, `--keep DIR` to keep the database for inspection.
"""

import os
import sys
import tempfile
import time


def run(ids: list[str], data_dir: str) -> int:
    os.environ["RICHARD_DATA_DIR"] = data_dir
    os.environ["RICHARD_BACKGROUND"] = "0"
    from server import config, db
    from server.intel import pipeline, registry
    from server.intel.adapters import SourceError

    if config.load().offline:
        print("RICHARD_OFFLINE is set, so nothing can be fetched.")
        return 2
    conn = db.connect("owner")
    failures = 0
    print(f"{'source':34} {'status':10} {'records':>7} {'items':>6} {'devs':>5} {'secs':>6}  detail")
    rows = conn.execute("SELECT * FROM sources WHERE id != 'manual' ORDER BY category, id").fetchall()
    for source in rows:
        if ids and source["id"] not in ids:
            continue
        if source["adapter"] in pipeline.PAID:
            # A throwaway database would forget the spend, so paid sources are never called here.
            print(f"{source['id']:34} {'skipped':10} {'':>7} {'':>6} {'':>5} {'':>6}  paid source")
            continue
        if not registry.configured(dict(source)) or source["adapter"] not in registry.FETCHERS:
            print(f"{source['id']:34} {'skipped':10} {'':>7} {'':>6} {'':>5} {'':>6}  not configured")
            continue
        if not source["enabled"]:
            print(f"{source['id']:34} {'skipped':10} {'':>7} {'':>6} {'':>5} {'':>6}  off by default")
            continue
        started = time.monotonic()
        context = pipeline.adapter_context(conn, source)
        try:
            batch = registry.FETCHERS[source["adapter"]](context)
            result = pipeline.ingest(conn, source["id"], batch)
            conn.commit()
            detail = ", ".join(
                f"{len(values)} {name}"
                for name, values in (
                    ("releases", batch.releases),
                    ("repos", batch.repos),
                    ("prices", batch.prices),
                    ("models", batch.bench_models),
                    ("scores", batch.results),
                )
                if values
            )
            print(
                f"{source['id']:34} {'ok':10} {batch.count():>7} {result['new_items']:>6} "
                f"{result['developments']:>5} {time.monotonic() - started:>6.1f}  {detail}"
            )
        except SourceError as error:
            conn.rollback()
            failures += 1
            print(
                f"{source['id']:34} {error.code:10} {'':>7} {'':>6} {'':>5} "
                f"{time.monotonic() - started:>6.1f}  {error.message}"
            )
        time.sleep(3.0 if source["platform"] in ("arxiv", "github") else 0.5)
    totals = {
        table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in ("items", "developments", "papers", "models", "repos", "releases", "prices",
                      "benchmark_results", "capabilities", "alerts")
    }  # fmt: skip
    print("\nstored: " + ", ".join(f"{name} {number}" for name, number in totals.items()))
    print(f"{failures} source(s) failed.")
    conn.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    from server import config

    args = list(sys.argv[1:] if argv is None else argv)
    config.load_dotenv()
    if "--keep" in args:
        at = args.index("--keep")
        directory = args[at + 1]
        del args[at : at + 2]
        return run(args, directory)
    with tempfile.TemporaryDirectory(prefix="richard-smoke-") as directory:
        return run(args, directory)


if __name__ == "__main__":
    raise SystemExit(main())
