from lichess_pipeline.download import artifact_for_month, monthly_filename


def test_month_urls_are_derived(config) -> None:
    artifact = artifact_for_month(config, "2026-06")
    assert monthly_filename("2026-06") == "lichess_db_standard_rated_2026-06.pgn.zst"
    assert (
        artifact.url
        == "https://database.lichess.org/standard/lichess_db_standard_rated_2026-06.pgn.zst"
    )
    assert artifact.torrent_url.endswith(".pgn.zst.torrent")
