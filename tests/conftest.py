from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from lichess_pipeline.config import ResearchConfig, load_config


@pytest.fixture
def config() -> ResearchConfig:
    cfg = load_config("config/research.yaml")
    filters = replace(
        cfg.filters,
        minimum_completed_plies=0,
        exclude_first_player_moves=0,
        exclude_one_legal_move_positions=False,
        remove_premove_like_moves=False,
    )
    return replace(cfg, filters=filters)


@pytest.fixture
def fixture_dir() -> Path:
    return Path(__file__).parent / "fixtures"
