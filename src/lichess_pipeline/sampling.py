"""Deterministic streaming reservoir sampling and inclusion metadata."""

from __future__ import annotations

import hashlib
import random
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise


def deterministic_seed(seed: int, stratum: str) -> int:
    digest = hashlib.sha256(f"{seed}:{stratum}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


@dataclass
class SampledItem[T]:
    item: T
    stratum: str
    population_count: int
    sampled_count: int
    inclusion_probability: float
    sampling_weight: float


class Reservoir[T]:
    def __init__(self, capacity: int, seed: int) -> None:
        if capacity <= 0:
            raise ValueError("reservoir capacity must be positive")
        self.capacity = capacity
        self.seen = 0
        self.items: list[T] = []
        self.random = random.Random(seed)

    def consider(self, item: T) -> None:
        self.seen += 1
        if len(self.items) < self.capacity:
            self.items.append(item)
            return
        index = self.random.randrange(self.seen)
        if index < self.capacity:
            self.items[index] = item


class StratifiedReservoir[T]:
    def __init__(self, capacity_per_stratum: int | Callable[[str], int], seed: int) -> None:
        self.capacity = capacity_per_stratum
        self.seed = seed
        self.reservoirs: dict[str, Reservoir[T]] = {}
        self.population_counts: defaultdict[str, int] = defaultdict(int)

    def consider(self, stratum: str, item: T) -> None:
        self.population_counts[stratum] += 1
        capacity = self.capacity(stratum) if callable(self.capacity) else self.capacity
        reservoir = self.reservoirs.setdefault(
            stratum, Reservoir(capacity, deterministic_seed(self.seed, stratum))
        )
        reservoir.consider(item)

    def results(self) -> list[SampledItem[T]]:
        output: list[SampledItem[T]] = []
        for stratum in sorted(self.reservoirs):
            reservoir = self.reservoirs[stratum]
            population = reservoir.seen
            selected = len(reservoir.items)
            probability = selected / population
            for item in reservoir.items:
                output.append(
                    SampledItem(item, stratum, population, selected, probability, 1 / probability)
                )
        return output


def elo_band(white_elo: int | None, black_elo: int | None, bands: tuple[int, ...]) -> str:
    values = [value for value in (white_elo, black_elo) if value is not None]
    if not values:
        return "missing"
    mean = sum(values) / len(values)
    for lower, upper in pairwise(bands):
        if lower <= mean < upper:
            return f"{lower}-{upper}"
    return "out_of_range"


def sampling_stratum(
    month: str, group: str, base: int | None, increment: int | None, elo: str
) -> str:
    return f"month={month}|group={group}|tc={base}+{increment}|elo={elo}"


def allocate_targets(
    populations: dict[str, int],
    total: int,
    *,
    allocation: str,
    weights: dict[str, float] | None = None,
) -> dict[str, int]:
    """Plan exact second-pass targets using a deterministic largest-remainder rule."""
    if total < 0:
        raise ValueError("total must be nonnegative")
    active = {key: count for key, count in populations.items() if count > 0}
    if not active or total == 0:
        return {key: 0 for key in populations}
    if allocation not in {"equal", "proportional"}:
        raise ValueError("allocation must be 'equal' or 'proportional'")
    weights = weights or {}
    scores = {
        key: (count if allocation == "proportional" else 1) * weights.get(key, 1.0)
        for key, count in active.items()
    }
    score_total = sum(scores.values())
    quotas = {key: total * score / score_total for key, score in scores.items()}
    targets = {key: min(active[key], int(quota)) for key, quota in quotas.items()}
    remaining = min(total, sum(active.values())) - sum(targets.values())
    order = sorted(
        active,
        key=lambda key: (quotas[key] - int(quotas[key]), active[key], key),
        reverse=True,
    )
    while remaining:
        changed = False
        for key in order:
            if targets[key] < active[key]:
                targets[key] += 1
                remaining -= 1
                changed = True
                if remaining == 0:
                    break
        if not changed:
            break
    return {key: targets.get(key, 0) for key in populations}


def systematic_ordinals(population: int, target: int, seed: int) -> set[int]:
    """Choose an exactly sized, evenly spread deterministic sample of 1-based ordinals."""
    if population < 0 or target < 0:
        raise ValueError("population and target must be nonnegative")
    if target >= population:
        return set(range(1, population + 1))
    if target == 0:
        return set()
    offset = random.Random(seed).random()
    return {
        min(population, int((index + offset) * population / target) + 1) for index in range(target)
    }
