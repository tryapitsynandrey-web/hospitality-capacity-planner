"""Erlang C staffing calculations."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Staffing:
    """Queue performance for a staffing level."""

    agents: int
    traffic_erlangs: float
    prob_wait: float
    service_level: float
    asa_min: float
    occupancy: float


def erlang_c(agents: int, traffic: float) -> float:
    """Return the probability that an arrival waits for an agent."""
    if agents < 1 or traffic < 0:
        raise ValueError("agents must be positive and traffic must be nonnegative")
    if traffic == 0:
        return 0.0
    if agents <= traffic:
        return 1.0

    blocking = 1.0
    for count in range(1, agents + 1):
        offered = traffic * blocking
        blocking = offered / (count + offered)
    return agents * blocking / (agents - traffic * (1.0 - blocking))


def evaluate(
    arrivals_per_hour: float, aht_min: float, agents: int, target_wait_min: float
) -> Staffing:
    """Evaluate queue performance at a given staffing level."""
    if arrivals_per_hour < 0 or aht_min <= 0 or target_wait_min < 0 or agents < 1:
        raise ValueError("arrivals and wait must be nonnegative; AHT and agents must be positive")

    traffic = arrivals_per_hour * aht_min / 60.0
    occupancy = traffic / agents
    if traffic == 0:
        return Staffing(agents, traffic, 0.0, 1.0, 0.0, 0.0)
    if agents <= traffic:
        return Staffing(agents, traffic, 1.0, 0.0, math.inf, occupancy)

    prob_wait = erlang_c(agents, traffic)
    spare_capacity = agents - traffic
    service_level = 1.0 - prob_wait * math.exp(-spare_capacity * target_wait_min / aht_min)
    asa_min = prob_wait * aht_min / spare_capacity
    return Staffing(agents, traffic, prob_wait, service_level, asa_min, occupancy)


def agents_needed(
    arrivals_per_hour: float,
    aht_min: float,
    target_wait_min: float,
    target_service_level: float,
    max_occupancy: float = 1.0,
    shrinkage: float = 0.0,
    max_agents: int = 500,
) -> int:
    """Find the fewest agents meeting service and occupancy targets."""
    if not 0 < target_service_level < 1:
        raise ValueError("target_service_level must be between zero and one")
    if not 0 < max_occupancy <= 1:
        raise ValueError("max_occupancy must be above zero and at most one")
    if not 0 <= shrinkage < 1:
        raise ValueError("shrinkage must be at least zero and below one")

    for agents in range(1, max_agents + 1):
        staffing = evaluate(arrivals_per_hour, aht_min, agents, target_wait_min)
        if staffing.service_level >= target_service_level and staffing.occupancy <= max_occupancy:
            return math.ceil(agents / (1.0 - shrinkage))
    raise ValueError("no staffing level within max_agents meets the targets")
