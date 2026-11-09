"""One retrieval parameter, several values, one tracked run per value.

    python -m newsflow.llm.sweep                                   # chunk_size 64 128 256
    python -m newsflow.llm.sweep --param retrieval.top_k --values 2 4 8

Before the sweep, the two references the table is read against: the Lab 2 model on
the same rows, and the LLM without retrieval. Then, for each value, the index is
rebuilt under exactly that one change and the evaluation runs; everything else in
conf/llm.yaml is held fixed. Afterwards the index is rebuilt under the file as
committed, so the index left in the database is the one the configuration describes
and the query path accepts.
"""

from __future__ import annotations

import argparse
import sys

from newsflow.llm import evaluate, index, settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--param", default="retrieval.chunk_size")
    parser.add_argument("--values", nargs="+", default=["64", "128", "256"])
    parser.add_argument(
        "--skip-references",
        action="store_true",
        help="do not rerun the champion and zero-shot references",
    )
    args = parser.parse_args(argv)

    base = settings.load()
    if not args.skip_references:
        evaluate.run(base, "champion")
        evaluate.run(base, "zeroshot")
    try:
        for value in args.values:
            cfg = settings.load([f"{args.param}={value}"])
            print(f"\n######## {args.param} = {value}")
            index.build(cfg)
            evaluate.run(cfg, "rag", sweep=args.param)
    finally:
        print("\nrestoring the index to conf/llm.yaml as committed")
        index.build(base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
