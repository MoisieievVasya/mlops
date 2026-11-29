"""Measure a deployed service from inside the cluster — the numbers of design 7.3.

    make bench            # runs this as a pod next to the services

For each concurrency level, N requests through the Service (so through kube-proxy, as a
real caller), timed on the client: p50 / p95 / p99 latency, throughput, errors. The
articles are held-out rows from the warehouse, so text lengths are real ones. Every
request carries article_id "bench-…", so its rows in the request log can be told apart.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests


def _articles(n: int) -> list[dict]:
    from newsflow.warehouse import fetch_dicts

    rows = fetch_dicts(
        """
        SELECT headline_norm, dek_norm, event_ts FROM features.article_features
         WHERE event_ts >= '2018-01-01' ORDER BY article_id LIMIT %(n)s
        """,
        {"n": n},
    )
    return [
        {
            "headline": r["headline_norm"],
            "dek": None if r["dek_norm"] == "<no_dek>" else r["dek_norm"],
            "published_at": r["event_ts"].date().isoformat(),
            "article_id": f"bench-{i}",
        }
        for i, r in enumerate(rows)
    ]


def _pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def run(url: str, path: str, bodies: list[dict], concurrency: int) -> dict:
    session = requests.Session()
    adapter = requests.adapters.HTTPAdapter(pool_maxsize=concurrency)
    session.mount("http://", adapter)

    def one(body: dict) -> tuple[float, int]:
        t0 = time.perf_counter()
        try:
            status = session.post(f"{url}{path}", json=body, timeout=30).status_code
        except requests.RequestException:
            status = 0
        return (time.perf_counter() - t0) * 1000, status

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(one, bodies))
    wall = time.perf_counter() - started
    lat = [ms for ms, s in results if s == 200]
    return {
        "path": path,
        "concurrency": concurrency,
        "requests": len(bodies),
        "errors": sum(1 for _, s in results if s != 200),
        "p50_ms": round(_pct(lat, 0.50), 1),
        "p95_ms": round(_pct(lat, 0.95), 1),
        "p99_ms": round(_pct(lat, 0.99), 1),
        "mean_ms": round(statistics.fmean(lat), 1),
        "throughput_rps": round(len(bodies) / wall, 1),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--ml", default="http://ml-service")
    parser.add_argument("--llm", default="http://llm-service")
    parser.add_argument("--n", type=int, default=400)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 4, 8])
    parser.add_argument("--llm-n", type=int, default=30)
    args = parser.parse_args(argv)

    articles = _articles(args.n)
    out = []
    session = requests.Session()
    session.post(f"{args.ml}/predict", json=articles[0], timeout=30)  # warm the connection
    for c in args.concurrency:
        out.append(run(args.ml, "/predict", articles, c))
        print(json.dumps(out[-1]), flush=True)
    if args.llm_n:
        try:
            ready = session.get(f"{args.llm}/readyz", timeout=5).status_code == 200
        except requests.RequestException:
            ready = False
        if ready:
            asks = [{"headline": a["headline"], "dek": a["dek"]} for a in articles[: args.llm_n]]
            retrieves = [{"query": a["headline"]} for a in articles[: args.llm_n]]
            for path, bodies in (("/retrieve", retrieves), ("/ask", asks)):
                out.append(run(args.llm, path, bodies, 1))
                print(json.dumps(out[-1]), flush=True)
        else:
            print(json.dumps({"path": "/ask", "skipped": "llm-service not ready"}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
