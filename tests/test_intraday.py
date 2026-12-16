import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "oracle"))

from cave import intraday, live  # noqa: E402


def test_sample_is_live_yubit_equity_only(tmp_path, monkeypatch):
    snap = tmp_path / "snapshot.json"
    snap.write_text(json.dumps({"roi": {"balance": 1000.0, "positions": []}}))
    monkeypatch.setattr(live, "mark", lambda roi: {"equity_usd": 1200.0})
    intraday._samples.clear()
    point = intraday.sample_once(snap)
    assert point["equity"] == 1200.0 and "coinbase" not in point
    assert [v for _, v in intraday.samples()] == [1200.0]


def test_sample_skips_until_yubit_snapshot_has_balance(tmp_path):
    snap = tmp_path / "snapshot.json"
    snap.write_text(json.dumps({"roi": {}}))
    assert intraday.sample_once(snap) is None


def test_daily_points_are_yubit_reads_plus_month_start():
    roi = {"month": "2026-09", "month_start": 883.73,
           "equity_series": [{"date": "2026-09-28", "t": "2026-09-28T12:03:31Z", "equity": 1256.14}]}
    pts = intraday.daily_points(roi)
    assert [v for _, v in pts] == [883.73, 1256.14]


def test_merge_backfill_replaces_samples_up_to_its_end():
    live = [(100, 1.0), (200, 2.0), (300, 3.0)]
    daily = [(10, 0.5), (250, 9.0)]
    series, kept_daily = intraday.merge_backfill(live, daily, {"end": 200, "points": [[50, 5.0], [200, 6.0]]})
    assert series == [(50, 5.0), (200, 6.0), (300, 3.0)]
    assert kept_daily == [(10, 0.5)]


def test_merge_backfill_without_file_is_a_no_op():
    assert intraday.merge_backfill([(1, 1.0)], [(2, 2.0)], None) == ([(1, 1.0)], [(2, 2.0)])


def test_reads_fill_the_stretch_before_sampling_began():
    # Samples are kept 7 days; between the backfill's end and the first sample only real reads exist.
    series, _ = intraday.merge_backfill([(400, 4.0)], [(250, 9.0), (450, 9.9)],
                                        {"end": 200, "points": [[200, 6.0]]}, read_times=[250, 450])
    assert series == [(200, 6.0), (250, 9.0), (400, 4.0)]


def test_snap_at_a_read_is_spread_back_over_the_time_since_the_previous_read():
    # Estimates drift (they can't see new trades) and jump when the new read lands on Oracle.
    samples = [(0, 100.0), (100, 110.0), (200, 120.0), (300, 160.0), (400, 161.0)]
    out = intraday.smooth_read_snaps(samples, read_times=[250])
    assert out[0] == (0, 100.0)                      # previous anchor untouched
    assert out[2] == (200, 160.0)                    # lands on the post-read level
    assert out[1] == (100, 130.0)                    # halfway → half the 40 jump
    assert out[3:] == samples[3:]                    # after the read: unchanged


def test_moves_long_after_a_read_lands_are_left_alone():
    samples = [(0, 100.0), (100, 101.0), (5000, 200.0)]
    assert intraday.smooth_read_snaps(samples, read_times=[50]) == samples


def test_small_moves_after_a_read_are_not_treated_as_snaps():
    samples = [(0, 100.0), (100, 101.0), (300, 103.0)]
    assert intraday.smooth_read_snaps(samples, read_times=[250]) == samples


def test_points_are_shown_net_of_money_added_and_taken_out():
    flows = [(100, -300.0), (200, 900.99)]
    pts = [(50, 1000.0), (150, 700.0), (250, 2100.0)]
    assert intraday.net_of_flows(pts, flows) == [(50, 1000.0), (150, 1000.0), (250, 1499.01)]
