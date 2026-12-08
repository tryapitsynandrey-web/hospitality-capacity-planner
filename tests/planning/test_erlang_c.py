"""Tests for Erlang C staffing calculations."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from shiftwise.planning.erlang_c import agents_needed, erlang_c, evaluate


def test_published_worked_example() -> None:
    wait_min = 1.0 / 3.0
    assert agents_needed(200.0, 3.0, wait_min, 0.8) == 14

    staffing = evaluate(200.0, 3.0, 14, wait_min)
    assert staffing.traffic_erlangs == 10.0
    assert staffing.prob_wait == pytest.approx(0.1741, abs=5e-4)
    assert staffing.service_level == pytest.approx(0.8884, abs=5e-4)
    assert staffing.asa_min * 60.0 == pytest.approx(7.8, abs=0.05)
    assert erlang_c(11, 10.0) == pytest.approx(0.6821, abs=5e-4)


@pytest.mark.parametrize("agents, traffic", [(1, 0.2), (3, 1.5), (8, 4.0), (15, 10.0)])
def test_erlang_c_matches_direct_sum(agents: int, traffic: float) -> None:
    offered = traffic**agents / math.factorial(agents)
    idle_sum = sum(traffic**count / math.factorial(count) for count in range(agents))
    expected = (offered * agents / (agents - traffic)) / (
        idle_sum + offered * agents / (agents - traffic)
    )
    assert erlang_c(agents, traffic) == pytest.approx(expected, rel=1e-12)


@given(
    arrivals=st.floats(min_value=0.01, max_value=500, allow_nan=False, allow_infinity=False),
    aht=st.floats(min_value=0.1, max_value=10, allow_nan=False, allow_infinity=False),
    wait=st.floats(min_value=0, max_value=2, allow_nan=False, allow_infinity=False),
    extra=st.integers(min_value=1, max_value=20),
)
def test_added_agent_improves_stable_queue(
    arrivals: float, aht: float, wait: float, extra: int
) -> None:
    traffic = arrivals * aht / 60.0
    agents = math.floor(traffic) + extra
    current = evaluate(arrivals, aht, agents, wait)
    added = evaluate(arrivals, aht, agents + 1, wait)

    assert added.service_level >= current.service_level - 1e-12
    assert added.asa_min <= current.asa_min + 1e-12
    assert current.occupancy == pytest.approx(traffic / agents)
    assert added.occupancy == pytest.approx(traffic / (agents + 1))


@given(
    arrivals=st.floats(min_value=0, max_value=300, allow_nan=False, allow_infinity=False),
    aht=st.floats(min_value=0.5, max_value=8, allow_nan=False, allow_infinity=False),
    wait=st.floats(min_value=0, max_value=2, allow_nan=False, allow_infinity=False),
    target=st.floats(min_value=0.1, max_value=0.95, allow_nan=False, allow_infinity=False),
    occupancy_limit=st.floats(min_value=0.2, max_value=1, allow_nan=False, allow_infinity=False),
)
def test_agents_needed_is_minimal(
    arrivals: float, aht: float, wait: float, target: float, occupancy_limit: float
) -> None:
    agents = agents_needed(arrivals, aht, wait, target, occupancy_limit)
    staffing = evaluate(arrivals, aht, agents, wait)
    assert staffing.service_level >= target
    assert staffing.occupancy <= occupancy_limit

    if agents > 1:
        previous = evaluate(arrivals, aht, agents - 1, wait)
        assert previous.service_level < target or previous.occupancy > occupancy_limit


def test_unstable_and_zero_arrivals() -> None:
    unstable = evaluate(200.0, 3.0, 10, 1.0 / 3.0)
    assert unstable.prob_wait == 1.0
    assert unstable.service_level == 0.0
    assert unstable.asa_min == math.inf
    assert unstable.occupancy == 1.0
    assert erlang_c(9, 10.0) == 1.0

    zero = evaluate(0.0, 3.0, 2, 0.0)
    assert zero.prob_wait == 0.0
    assert zero.service_level == 1.0
    assert zero.asa_min == 0.0
    assert zero.occupancy == 0.0
    assert erlang_c(2, 0.0) == 0.0
    assert agents_needed(0.0, 3.0, 0.0, 0.8) == 1


def test_shrinkage_gross_up() -> None:
    assert agents_needed(200.0, 3.0, 1.0 / 3.0, 0.8, shrinkage=0.2) == 18
    assert agents_needed(0.0, 3.0, 0.0, 0.8, shrinkage=0.5) == 2


@pytest.mark.parametrize("agents, traffic", [(0, 1.0), (-1, 1.0), (1, -0.1)])
def test_erlang_c_rejects_invalid_input(agents: int, traffic: float) -> None:
    with pytest.raises(ValueError):
        erlang_c(agents, traffic)


@pytest.mark.parametrize(
    "arrivals, aht, agents, wait",
    [
        (-1.0, 3.0, 1, 0.0),
        (1.0, 0.0, 1, 0.0),
        (1.0, -1.0, 1, 0.0),
        (1.0, 3.0, 0, 0.0),
        (1.0, 3.0, 1, -1.0),
    ],
)
def test_evaluate_rejects_invalid_input(
    arrivals: float, aht: float, agents: int, wait: float
) -> None:
    with pytest.raises(ValueError):
        evaluate(arrivals, aht, agents, wait)


@pytest.mark.parametrize(
    "overrides",
    [
        {"target_service_level": 0.0},
        {"target_service_level": 1.0},
        {"max_occupancy": 0.0},
        {"max_occupancy": 1.1},
        {"shrinkage": -0.1},
        {"shrinkage": 1.0},
        {"max_agents": 0},
        {"max_agents": 10},
    ],
)
def test_agents_needed_rejects_invalid_or_unreachable(overrides: dict[str, float | int]) -> None:
    arguments: dict[str, float | int] = {
        "arrivals_per_hour": 200.0,
        "aht_min": 3.0,
        "target_wait_min": 1.0 / 3.0,
        "target_service_level": 0.8,
    }
    arguments.update(overrides)
    with pytest.raises(ValueError):
        agents_needed(**arguments)


@pytest.mark.parametrize(
    "arrivals, aht, wait",
    [(-1.0, 3.0, 0.0), (1.0, 0.0, 0.0), (1.0, 3.0, -1.0)],
)
def test_agents_needed_rejects_invalid_queue_input(
    arrivals: float, aht: float, wait: float
) -> None:
    with pytest.raises(ValueError):
        agents_needed(arrivals, aht, wait, 0.8)
