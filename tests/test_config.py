from argparse import Namespace
from dataclasses import replace
from pathlib import Path

import pytest

import lichess_pipeline.cli as cli
from lichess_pipeline.cli import command_run
from lichess_pipeline.download import monthly_filename

STUDY_MONTHS = (
    "2025-08",
    "2025-10",
    "2025-12",
    "2026-01",
    "2026-03",
    "2026-06",
)


def test_exact_study_months_have_complete_metadata(config) -> None:
    assert config.source.months == STUDY_MONTHS
    assert set(config.source.monthly_metadata) == set(STUDY_MONTHS)
    for month in STUDY_MONTHS:
        metadata = config.source.monthly_metadata[month]
        assert isinstance(metadata["compressed_size"], int)
        assert isinstance(metadata["expected_games"], int)
        assert len(str(metadata["expected_sha256"])) == 64


def test_source_metadata_cannot_include_unselected_months(config) -> None:
    with pytest.raises(ValueError, match=r"must match source\.months exactly"):
        replace(config.source, months=("2026-01",))


def test_dedicated_stockfish_config_defaults(config) -> None:
    assert config.stockfish_config_path is not None
    assert config.stockfish_config_path.name == "stockfish.yaml"
    assert config.stockfish.executable == Path("stockfish")
    assert config.stockfish.low_depth == 1
    assert config.stockfish.high_depth == 22


def test_full_pipeline_dry_run_has_no_side_effects(config, capsys) -> None:
    args = Namespace(
        months=["2026-01"],
        dry_run=True,
        no_download=False,
        skip_stockfish=False,
    )
    assert command_run(args, config) == 0
    output = capsys.readouterr().out
    assert "FULL PIPELINE DRY RUN" in output
    assert "depth 1/22" in output


def test_full_pipeline_orchestrates_all_stages(config, tmp_path, monkeypatch) -> None:
    paths = replace(
        config.paths,
        raw=tmp_path / "raw",
        interim=tmp_path / "interim",
        processed=tmp_path / "processed",
        manifests=tmp_path / "manifests",
        logs=tmp_path / "logs",
    )
    stockfish = replace(config.stockfish, executable=tmp_path / "stockfish.exe")
    cfg = replace(config, paths=paths, stockfish=stockfish)
    paths.raw.mkdir()
    (paths.raw / monthly_filename("2026-01")).write_bytes(b"existing source")
    stockfish.executable.write_bytes(b"test executable")
    stages: list[str] = []

    monkeypatch.setattr(cli, "command_clean", lambda args, cfg: stages.append("clean") or 0)
    monkeypatch.setattr(cli, "command_summarize", lambda args, cfg: stages.append("summarize") or 0)
    monkeypatch.setattr(cli, "command_validate", lambda args, cfg: stages.append("validate") or 0)
    monkeypatch.setattr(cli, "command_stockfish", lambda args, cfg: stages.append("stockfish") or 0)
    args = Namespace(
        months=["2026-01"],
        dry_run=False,
        no_download=False,
        skip_stockfish=False,
        resume=False,
        max_games=None,
        max_moves=None,
        max_errors=100,
        log_level="INFO",
    )

    assert command_run(args, cfg) == 0
    assert stages == ["clean", "summarize", "validate", "stockfish", "validate"]
