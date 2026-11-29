"""One task, one trace.

    make agent Q="Which section is 'Lakers beat the Celtics in overtime' for?"
    make agent Q="..." FAULT=predict      # predict returns a transient 503 every time

Prints the reply, the stop reason, and the path of the trace.
"""

from __future__ import annotations

import argparse
import sys

from newsflow.agent import config
from newsflow.agent.loop import Agent
from newsflow.agent.show import render


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("task")
    parser.add_argument(
        "--fault", action="append", default=[], help="a tool that fails transiently"
    )
    parser.add_argument("--temperature", type=float, default=None)
    args = parser.parse_args(argv)
    overrides = {} if args.temperature is None else {"llm.temperature": args.temperature}
    agent = Agent(config.load(overrides), faults={name: "transient" for name in args.fault})
    result = agent.run(args.task)
    print(render(result.trace_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
