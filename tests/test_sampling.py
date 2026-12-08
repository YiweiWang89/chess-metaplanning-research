from lichess_pipeline.sampling import (
    Reservoir,
    StratifiedReservoir,
    allocate_targets,
    systematic_ordinals,
)


def test_reservoir_is_deterministic_and_not_first_n() -> None:
    left = Reservoir[int](5, 42)
    right = Reservoir[int](5, 42)
    for value in range(100):
        left.consider(value)
        right.consider(value)
    assert left.items == right.items
    assert left.items != list(range(5))


def test_stratified_probabilities_and_weights() -> None:
    sampler = StratifiedReservoir[int](2, 7)
    for value in range(10):
        sampler.consider("blitz", value)
    results = sampler.results()
    assert len(results) == 2
    assert all(item.population_count == 10 for item in results)
    assert all(item.inclusion_probability == 0.2 for item in results)
    assert all(item.sampling_weight == 5 for item in results)


def test_exact_allocations_support_equal_proportional_and_weights() -> None:
    populations = {"Bullet": 90, "Rapid": 10}
    assert allocate_targets(populations, 20, allocation="proportional") == {
        "Bullet": 18,
        "Rapid": 2,
    }
    assert allocate_targets(populations, 20, allocation="equal") == {
        "Bullet": 10,
        "Rapid": 10,
    }
    weighted = allocate_targets(populations, 20, allocation="proportional", weights={"Rapid": 9.0})
    assert weighted == {"Bullet": 10, "Rapid": 10}


def test_systematic_ordinals_are_exact_spread_and_deterministic() -> None:
    selected = systematic_ordinals(1_000, 25, 20260719)
    assert len(selected) == 25
    assert selected == systematic_ordinals(1_000, 25, 20260719)
    assert min(selected) > 1
    assert max(selected) < 1_000
    assert systematic_ordinals(3, 5, 1) == {1, 2, 3}
