from analysis import config as analysis_config


def test_player_key_matches_sampling_normalization() -> None:
    assert analysis_config.player_key(" Blackmird ") == "blackmird"
    assert analysis_config.player_key("blackmird") == "blackmird"
    assert analysis_config.player_key("Straße") == "strasse"


def test_player_key_rejects_non_registered_placeholders() -> None:
    for value in (None, "", "?", "-", "anonymous", "ANON"):
        assert analysis_config.player_key(value) is None
