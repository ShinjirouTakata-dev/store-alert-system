import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ble_receiver import ZoneTracker  # noqa: E402

TAG = "uuid-x:1:1001"


def feed(tracker, zone, rssi, t0, n=3, step=5.0):
    events = []
    for i in range(n):
        tracker.add_sample(TAG, zone, rssi, t0 + i * step)
        events.extend(tracker.evaluate(TAG, t0 + i * step))
    return events


def test_strongest_zone_wins_on_enter():
    tr = ZoneTracker()
    feed(tr, "entrance", -55, 0.0)
    feed(tr, "register", -80, 1.0)
    assert tr.current_zone(TAG) == "entrance"


def test_hysteresis_blocks_small_margin_flap():
    tr = ZoneTracker(hysteresis_db=5.0, confirm_count=2)
    feed(tr, "entrance", -60, 0.0)
    assert tr.current_zone(TAG) == "entrance"
    # register is only 3 dB stronger: inside the hysteresis margin
    events = feed(tr, "register", -57, 20.0)
    assert tr.current_zone(TAG) == "entrance"
    assert not any(e["type"] == "change" for e in events)


def test_zone_changes_after_confirmed_stronger_zone():
    tr = ZoneTracker(hysteresis_db=5.0, confirm_count=2)
    feed(tr, "entrance", -75, 0.0)
    assert tr.current_zone(TAG) == "entrance"
    # register now clearly stronger (-55 vs -75) over repeated batches
    feed(tr, "register", -55, 20.0)
    feed(tr, "register", -55, 30.0)
    feed(tr, "register", -55, 40.0)
    assert tr.current_zone(TAG) == "register"


def test_exit_after_signal_gap():
    tr = ZoneTracker(exit_sec=45.0)
    feed(tr, "entrance", -55, 0.0)
    assert tr.current_zone(TAG) == "entrance"
    events = tr.tick(100.0)  # no samples for ~90 s
    assert tr.current_zone(TAG) is None
    assert any(e["type"] == "exit" for e in events)
