"""Failure injection: dropped sensor messages, slow tools, missing parts.

Everything is seeded so a scenario can be reproduced exactly.  Message drops
are derived from the message sequence number (order-independent); tool delays
and failures use a locked RNG because tool calls are sequential in the graph.
"""

from __future__ import annotations

import functools
import random
import threading
import time
from dataclasses import dataclass, field


class ToolUnavailable(RuntimeError):
    """Transient tool failure the agents are expected to retry."""


@dataclass
class InjectionConfig:
    drop_rate: float = 0.05
    tool_delay_seconds: tuple[float, float] = (0.01, 0.05)
    tool_failure_rate: float = 0.15
    out_of_stock_parts: list[str] = field(default_factory=lambda: ["HPC_BLADE_SET"])
    seed: int = 42


class FaultInjector:
    def __init__(self, config: InjectionConfig | None = None):
        self.config = config or InjectionConfig()
        self._rng = random.Random(self.config.seed)
        self._lock = threading.Lock()
        self.tool_calls = 0
        self.tool_failures = 0
        self.total_delay = 0.0

    # -- sensor stream -----------------------------------------------------
    def should_drop(self, message) -> bool:
        if self.config.drop_rate <= 0:
            return False
        rng = random.Random(self.config.seed * 1_000_003 ^ int(message.seq))
        return rng.random() < self.config.drop_rate

    # -- tool calls --------------------------------------------------------
    def wrap_tool(self, fn, name: str | None = None):
        name = name or getattr(fn, "__name__", "tool")

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with self._lock:
                self.tool_calls += 1
                low, high = self.config.tool_delay_seconds
                delay = self._rng.uniform(low, high) if high > 0 else 0.0
                fail = self._rng.random() < self.config.tool_failure_rate
            if delay > 0:
                time.sleep(delay)
                self.total_delay += delay
            if fail:
                with self._lock:
                    self.tool_failures += 1
                raise ToolUnavailable(f"{name} temporarily unavailable")
            return fn(*args, **kwargs)

        return wrapper

    # -- inventory ---------------------------------------------------------
    def apply_inventory_faults(self, inventory) -> list[str]:
        applied = []
        for part_id in self.config.out_of_stock_parts:
            result = inventory.set_out_of_stock(part_id, True)
            if result.get("ok"):
                applied.append(part_id)
        return applied

    def summary(self) -> dict:
        return {
            "drop_rate": self.config.drop_rate,
            "tool_calls": self.tool_calls,
            "tool_failures": self.tool_failures,
            "total_delay_s": round(self.total_delay, 3),
            "out_of_stock": list(self.config.out_of_stock_parts),
        }


def retry(fn, attempts: int = 3, base_delay: float = 0.0):
    """Call ``fn`` retrying :class:`ToolUnavailable`; returns ``(value, error)``."""
    last = None
    for attempt in range(attempts):
        try:
            return fn(), None
        except ToolUnavailable as exc:
            last = str(exc)
            if attempt < attempts - 1 and base_delay:
                time.sleep(base_delay * (2 ** attempt))
    return None, last
