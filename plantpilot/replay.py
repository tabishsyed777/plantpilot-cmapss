"""Replay simulator: streams C-MAPSS sensor cycles for a set of engines.

Transport is pluggable:

* ``InProcessBus`` -- a thread-safe queue, the default fallback;
* ``MQTTBus``      -- Mosquitto (or any broker) via paho-mqtt when available.

The simulator is deterministic: messages are emitted round-robin by cycle with
a virtual clock (one cycle = one simulated hour by default).  ``speed`` is a
real-time multiplier; ``0`` replays as fast as possible.
"""

from __future__ import annotations

import json
import queue
import threading
import time
import warnings
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import pandas as pd

from . import config


@dataclass
class SensorMessage:
    engine_id: int
    cycle: int
    ts: datetime
    settings: dict
    sensors: dict
    seq: int
    dropped: bool = False

    def to_dict(self) -> dict:
        return {
            "engine_id": self.engine_id,
            "cycle": self.cycle,
            "ts": self.ts.isoformat(),
            "settings": self.settings,
            "sensors": self.sensors,
            "seq": self.seq,
            "dropped": self.dropped,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> SensorMessage:
        return cls(
            engine_id=payload["engine_id"],
            cycle=payload["cycle"],
            ts=datetime.fromisoformat(payload["ts"]),
            settings=payload["settings"],
            sensors=payload["sensors"],
            seq=payload["seq"],
            dropped=payload.get("dropped", False),
        )


@dataclass
class ReplayStats:
    emitted: int = 0
    dropped: int = 0
    engines: int = 0
    cycles: int = 0
    per_engine: dict = field(default_factory=dict)


# --------------------------------------------------------------------------
# Transports
# --------------------------------------------------------------------------
class InProcessBus:
    """Queue-backed bus used as the default transport and as MQTT fallback."""

    name = "in-process"

    def __init__(self):
        self._queue: queue.Queue = queue.Queue()

    def publish(self, message: SensorMessage) -> None:
        self._queue.put(message)

    def subscribe(self) -> Iterator[SensorMessage]:
        while True:
            item = self._queue.get()
            if item is None:  # sentinel closes the stream
                break
            yield item

    def close(self) -> None:
        self._queue.put(None)


class MQTTBus:
    """Publish sensor messages to an MQTT topic (Mosquitto-compatible)."""

    name = "mqtt"

    def __init__(self, host: str = config.MQTT_HOST, port: int = config.MQTT_PORT,
                 topic: str = config.MQTT_TOPIC, connect_timeout: float = 2.0):
        import paho.mqtt.client as mqtt

        self.topic = topic
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.connect(host, port, keepalive=30)
        self.client.loop_start()

    def publish(self, message: SensorMessage) -> None:
        self.client.publish(self.topic, json.dumps(message.to_dict()))

    def close(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()


def make_bus(prefer_mqtt: bool = False, **kwargs):
    """Return an MQTT bus when requested and reachable, else the in-process bus."""
    if prefer_mqtt:
        try:
            return MQTTBus(**kwargs)
        except Exception as exc:  # broker missing / paho missing
            warnings.warn(f"MQTT unavailable ({exc}); using in-process queue", stacklevel=2)
    return InProcessBus()


# --------------------------------------------------------------------------
# Simulator
# --------------------------------------------------------------------------
class ReplaySimulator:
    def __init__(
        self,
        engines: dict[int, pd.DataFrame],
        speed: float = config.REPLAY_SPEED,
        cycle_seconds: float = 1.0,
        cycle_hours: float = 1.0,
        start_time: datetime | None = None,
        drop_fn: Callable[[SensorMessage], bool] | None = None,
        max_cycles: int | None = None,
    ):
        self.engines = {int(k): v.sort_values("cycle") for k, v in engines.items()}
        self.speed = speed
        self.cycle_seconds = cycle_seconds
        self.cycle_hours = cycle_hours
        self.start_time = start_time or datetime(2026, 1, 1)
        self.drop_fn = drop_fn
        self.max_cycles = max_cycles
        self.stats = ReplayStats(engines=len(self.engines))

    def _sleep(self) -> None:
        if self.speed > 0:
            time.sleep(self.cycle_seconds / self.speed)

    def messages(self) -> Iterator[SensorMessage]:
        """Yield messages round-robin by cycle, applying optional drops."""
        rows = {
            unit: {int(r.cycle): r for r in frame.itertuples(index=False)}
            for unit, frame in self.engines.items()
        }
        max_cycle = max((max(r) for r in rows.values() if r), default=0)
        if self.max_cycles is not None:
            max_cycle = min(max_cycle, self.max_cycles)
        seq = 0
        for cycle in range(1, max_cycle + 1):
            for unit in sorted(rows):
                row = rows[unit].get(cycle)
                if row is None:
                    continue
                msg = SensorMessage(
                    engine_id=unit,
                    cycle=cycle,
                    ts=self.start_time + timedelta(hours=cycle * self.cycle_hours),
                    settings={c: float(getattr(row, c)) for c in config.SETTING_COLS},
                    sensors={c: float(getattr(row, c)) for c in config.SENSOR_COLS},
                    seq=seq,
                )
                seq += 1
                if self.drop_fn is not None and self.drop_fn(msg):
                    msg.dropped = True
                    self.stats.dropped += 1
                    continue
                self.stats.emitted += 1
                self.stats.per_engine[unit] = self.stats.per_engine.get(unit, 0) + 1
                yield msg
            self.stats.cycles = cycle
            self._sleep()

    def run(self, bus=None) -> ReplayStats:
        """Publish every message to ``bus`` (in-process queue by default)."""
        bus = bus or InProcessBus()
        for message in self.messages():
            bus.publish(message)
        if isinstance(bus, InProcessBus):
            bus.close()
        return self.stats

    def run_async(self, bus=None) -> tuple[object, threading.Thread]:
        """Publish in a background thread; returns ``(bus, thread)``."""
        bus = bus or InProcessBus()

        def _worker():
            self.run(bus)

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
        return bus, thread


def select_engines(frames: dict[int, pd.DataFrame], engine_ids: list[int],
                   n: int = config.REPLAY_ENGINES) -> dict[int, pd.DataFrame]:
    """Pick the first ``n`` requested engines that exist in ``frames``."""
    chosen: dict[int, pd.DataFrame] = {}
    for engine_id in engine_ids:
        if engine_id in frames:
            chosen[engine_id] = frames[engine_id]
        if len(chosen) >= n:
            break
    return chosen
