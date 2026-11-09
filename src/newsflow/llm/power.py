"""The local model's bill: GPU energy, sampled from the card's own sensor.

A self-hosted model has no invoice, so "cost per run" is the resource it consumed.
nvidia-smi reports board power draw; sampling it every 200 ms through the run and
integrating gives watt-hours, and watt-hours times the tariff in conf/llm.yaml gives
money. Peak memory is recorded with it because memory, not compute, is what decides
whether this model fits beside the rest of the stack (design R9).
"""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from dataclasses import dataclass


@dataclass
class GpuReading:
    name: str
    seconds: float
    mean_watts: float
    energy_wh: float
    peak_memory_mib: float
    samples: int


class GpuSampler:
    """Context manager: `with GpuSampler() as gpu: ...; gpu.reading`. None without a GPU."""

    def __init__(self, interval_ms: int = 200):
        self.interval_ms = interval_ms
        self.reading: GpuReading | None = None
        self._samples: list[tuple[float, float, float]] = []
        self._name = ""
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> GpuSampler:
        smi = shutil.which("nvidia-smi")
        if smi is None:
            return self
        names = subprocess.run(  # noqa: S603
            [smi, "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.splitlines()
        self._name = names[0].strip() if names else ""
        self._proc = subprocess.Popen(  # noqa: S603
            [
                smi,
                "--query-gpu=power.draw,memory.used",
                "--format=csv,noheader,nounits",
                f"-lms={self.interval_ms}",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self._started = time.perf_counter()
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()
        return self

    def _read(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        for line in self._proc.stdout:
            try:
                watts, mem = (float(x) for x in line.split(","))
            except ValueError:
                continue
            self._samples.append((time.perf_counter(), watts, mem))

    def __exit__(self, *exc) -> None:
        if self._proc is None:
            return
        elapsed = time.perf_counter() - self._started
        self._proc.terminate()
        self._proc.wait(timeout=5)
        if self._thread is not None:
            self._thread.join(timeout=2)
        if not self._samples:
            return
        mean_watts = sum(w for _, w, _ in self._samples) / len(self._samples)
        self.reading = GpuReading(
            name=self._name,
            seconds=elapsed,
            mean_watts=mean_watts,
            energy_wh=mean_watts * elapsed / 3600,
            peak_memory_mib=max(m for _, _, m in self._samples),
            samples=len(self._samples),
        )
