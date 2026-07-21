from lichess_pipeline.filters import game_analysis_ready


def test_bullet_is_retained_but_out_of_scope(config) -> None:
    game = {
        "flag_unrated": False,
        "flag_short_game": False,
        "flag_nonstandard_variant": False,
        "flag_out_of_scope_time_control": True,
        "flag_missing_clock": False,
        "flag_unfinished_or_abandoned": False,
        "flag_unusual_termination": False,
        "flag_missing_elo": False,
    }
    included, reasons = game_analysis_ready(game, config.filters)
    assert not included
    assert reasons == ["out_of_scope_time_control"]
