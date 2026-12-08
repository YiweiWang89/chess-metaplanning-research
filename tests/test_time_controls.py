from lichess_pipeline.time_controls import lichess_speed_category, parse_time_control


def test_required_controls_preserve_components() -> None:
    cases = {
        "60+0": (60, 0, 60, "Bullet"),
        "180+0": (180, 0, 180, "Blitz"),
        "180+2": (180, 2, 260, "Blitz"),
        "300+0": (300, 0, 300, "Blitz"),
        "300+3": (300, 3, 420, "Blitz"),
        "600+0": (600, 0, 600, "Rapid"),
        "600+5": (600, 5, 800, "Rapid"),
        "900+10": (900, 10, 1300, "Rapid"),
        "1800+0": (1800, 0, 1800, "Classical"),
    }
    for raw, expected in cases.items():
        parsed = parse_time_control(raw)
        assert (
            parsed.base_seconds,
            parsed.increment_seconds,
            parsed.estimated_duration_seconds,
            parsed.analysis_time_control_group,
        ) == expected


def test_unknown_and_correspondence_are_explicit() -> None:
    assert parse_time_control("-").analysis_time_control_group == "Unknown"
    assert parse_time_control("1/86400").analysis_time_control_group == "Correspondence"
    assert lichess_speed_category(29) == "UltraBullet"
    assert lichess_speed_category(30) == "Bullet"
