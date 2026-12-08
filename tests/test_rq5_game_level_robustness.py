import pandas as pd

from analysis.rq5_game_level_robustness import assign_game_folds


def test_assign_game_folds_keeps_games_intact() -> None:
    game_ids = pd.Series(["g1", "g1", "g2", "g3", "g2", "g3"])

    folds = assign_game_folds(game_ids, seed=7)

    assigned = pd.DataFrame({"game_id": game_ids, "fold": folds})
    assert assigned.groupby("game_id")["fold"].nunique().max() == 1


def test_assign_game_folds_is_deterministic_and_binary() -> None:
    game_ids = pd.Series([f"g{i}" for i in range(100)])

    first = assign_game_folds(game_ids, seed=7)
    second = assign_game_folds(game_ids.sample(frac=1, random_state=11), seed=7)

    first_map = dict(zip(game_ids, first))
    second_map = dict(zip(game_ids.sample(frac=1, random_state=11), second))
    assert first_map == second_map
    assert set(first.unique()) == {0, 1}


def test_assign_game_folds_rejects_missing_game_ids() -> None:
    game_ids = pd.Series(["g1", None, "g2"])

    try:
        assign_game_folds(game_ids, seed=7)
    except ValueError as exc:
        assert "missing game_id" in str(exc)
    else:
        raise AssertionError("missing game IDs should be rejected")
