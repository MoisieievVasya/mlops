"""Start the local vLLM server from conf/llm.yaml. `make llm-serve` runs this.

vLLM is not a dependency of this project: it is pinned to the version in the config
and run through `uvx` in its own tool environment, so its torch and CUDA wheels never
enter the project's lock file or CI. The command is built from the config rather than
written in the Makefile, so the served model name and port the client calls are the
ones the server was started with.

Two environment switches, both measured necessities on the reference laptop rather than
tuning:
  VLLM_SERVER_DEV_MODE=1         exposes /reset_prefix_cache, which the evaluation calls
                                 so that the first prompt of every run is a cold one;
  VLLM_USE_FLASHINFER_SAMPLER=0  FlashInfer JIT-compiles its sampler with nvcc, and a
                                 machine with the NVIDIA driver but no CUDA toolkit has
                                 none; vLLM's own sampler needs nothing extra.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import sys
from urllib.parse import urlparse

from newsflow.llm import settings

ENV = {"VLLM_SERVER_DEV_MODE": "1", "VLLM_USE_FLASHINFER_SAMPLER": "0"}


def command(cfg: dict) -> list[str]:
    serve, llm = cfg["serve"], cfg["llm"]
    target = urlparse(llm["base_url"])
    if target.port != serve["port"]:
        raise SystemExit(f"llm.base_url port {target.port} != serve.port {serve['port']}")
    tools = (
        ["--enable-auto-tool-choice", "--tool-call-parser", serve["tool_call_parser"]]
        if serve.get("tool_call_parser")
        else []
    )
    return [
        "uvx",
        "--python",
        "3.12",
        "--from",
        f"vllm=={serve['vllm_version']}",
        "vllm",
        "serve",
        serve["hf_model"],
        "--served-model-name",
        llm["model"],
        "--host",
        serve["host"],
        "--port",
        str(serve["port"]),
        "--max-model-len",
        str(serve["max_model_len"]),
        "--gpu-memory-utilization",
        str(serve["gpu_memory_utilization"]),
        "--max-num-seqs",
        str(serve["max_num_seqs"]),
        "--enable-prompt-tokens-details",
        "--seed",
        str(llm["seed"]),
        *tools,
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--print", action="store_true", help="print the command, do not run it")
    args = parser.parse_args(argv)
    argv_ = command(settings.load())
    print(" ".join(f"{k}={v}" for k, v in ENV.items()), shlex.join(argv_), flush=True)
    if args.print:
        return 0
    if shutil.which("uvx") is None:
        raise SystemExit("uvx not found — install uv (https://docs.astral.sh/uv/)")
    os.execvpe(argv_[0], argv_, os.environ | ENV)  # noqa: S606 - argv built from the config


if __name__ == "__main__":
    sys.exit(main())
