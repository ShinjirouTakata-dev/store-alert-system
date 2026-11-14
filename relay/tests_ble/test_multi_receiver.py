"""Regression tests for multi-receiver duplication (requirement B).

Several Android receivers may hear the same beacon at the same time, and
a receiver may re-send the same batch. Neither must duplicate the tag's
current position on the dashboard, its zone events, or its stay series:
per tag there is exactly one current zone and one stay series.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ble_receiver import BleBridge, ZoneTracker  # noqa: E402

UUID = "11111111-2222-3333-4444-555555555555"
TAG = f"{UUID}:1:1001"
T0 = 1_760_000_000.0


def make_bridge(tmp_path):
    return BleBridge(tmp_path / "ble.db",
                     holders={"1001": {"name": "従業員A", "role": "cashier"}},
                     enforce_work_hours=False)


def report(bridge, receiver_id, zone, ts, rssi, minor=1001):
    return bridge.ingest({
        "receiver_id": receiver_id, "zone_id": zone, "timestamp": ts,
        "readings": [{"uuid": UUID, "major": 1, "minor": minor,
                      "rssi": rssi, "emergency": False}],
    })


def events_of(bridge, type_=None):
    events = bridge.store.zone_events(tag=TAG)
    if type_:
        events = [e for e in events if e["type"] == type_]
    return events


def test_three_receivers_one_position_one_stay(tmp_path):
    """Same tag heard by 3 receivers (two in one zone) at the same time:
    the current position is a single entry, one enter event, one stay."""
    bridge = make_bridge(tmp_path)
    # Two fixed receivers in "entrance", one in "register", all reporting
    # the same tag within the same second.
    report(bridge, "rx-ent-1", "entrance", T0, -55)
    report(bridge, "rx-ent-2", "entrance", T0 + 0.2, -58)
    report(bridge, "rx-reg-1", "register", T0 + 0.4, -82)

    positions = bridge.current(now=T0 + 1)
    assert len(positions) == 1
    assert positions[0]["tag"] == TAG
    assert positions[0]["zone"] == "entrance"

    enters = events_of(bridge, "enter")
    assert len(enters) == 1
    assert enters[0]["zone_id"] == "entrance"

    stays = bridge.stays(minor=1001, since=T0 - 10, until=T0 + 60)
    assert len(stays) == 1
    assert stays[0]["zone"] == "entrance"


def test_identical_batch_resend_is_deduped(tmp_path):
    """An HTTP-level retry of the identical batch (same timestamp) must
    not duplicate raw rows, zone events, or stays."""
    bridge = make_bridge(tmp_path)
    payload = {"receiver_id": "rx-ent-1", "zone_id": "entrance",
               "timestamp": T0,
               "readings": [{"uuid": UUID, "major": 1, "minor": 1001,
                             "rssi": -55, "emergency": False}]}
    bridge.ingest(payload)
    raw_after_first = bridge.store.count("raw_readings")
    events_after_first = len(events_of(bridge))

    bridge.ingest(payload)  # exact re-send
    bridge.ingest(payload)  # and once more

    assert bridge.store.count("raw_readings") == raw_after_first
    assert len(events_of(bridge)) == events_after_first
    stays = bridge.stays(minor=1001, since=T0 - 10, until=T0 + 60)
    assert len(stays) == 1


def test_restamped_retry_does_not_create_events(tmp_path):
    """The app re-stamps the batch timestamp when it retries a failed
    POST, so server-side identity dedup cannot catch it. The zone
    decision must still be idempotent: no extra events, one stay."""
    bridge = make_bridge(tmp_path)
    report(bridge, "rx-ent-1", "entrance", T0, -55)
    assert len(events_of(bridge, "enter")) == 1

    # Same readings, delivered again 5 s later as a "new" batch.
    report(bridge, "rx-ent-1", "entrance", T0 + 5, -55)
    report(bridge, "rx-ent-1", "entrance", T0 + 10, -56)

    assert len(events_of(bridge)) == 1  # still only the enter
    stays = bridge.stays(minor=1001, since=T0 - 10, until=T0 + 60)
    assert len(stays) == 1
    assert stays[0]["zone"] == "entrance"


def test_zone_change_with_two_receivers_fires_once(tmp_path):
    """When the tag moves and two receivers in the new zone report it at
    the same time, exactly one change event is emitted and the stay
    series has two segments (not duplicated per receiver)."""
    bridge = make_bridge(tmp_path)
    report(bridge, "rx-ent-1", "entrance", T0, -55)
    report(bridge, "rx-ent-2", "entrance", T0 + 1, -56)
    assert bridge.tracker.current_zone(TAG) == "entrance"

    # Tag moves to register; both register receivers hear it strongly,
    # entrance receivers keep hearing it weakly. Two evaluation rounds
    # (confirm_count=2) at distinct times are required for the change.
    for dt in (30.0, 40.0, 50.0):
        report(bridge, "rx-reg-1", "register", T0 + dt, -52)
        report(bridge, "rx-reg-2", "register", T0 + dt + 0.2, -54)
        report(bridge, "rx-ent-1", "entrance", T0 + dt + 0.4, -85)

    assert bridge.tracker.current_zone(TAG) == "register"
    changes = events_of(bridge, "change")
    assert len(changes) == 1
    assert changes[0]["prev_zone"] == "entrance"
    assert changes[0]["zone_id"] == "register"

    stays = bridge.stays(minor=1001, since=T0 - 10, until=T0 + 120)
    assert [s["zone"] for s in stays] == ["entrance", "register"]


def test_evaluate_same_state_is_idempotent():
    """evaluate() at the same timestamp with no new samples must not
    advance the hysteresis candidate counter: ingest() evaluates a tag
    and then ticks all tags at the same timestamp, which used to count
    a challenger twice for a single moment."""
    tr = ZoneTracker(hysteresis_db=5.0, confirm_count=2)
    tag = "uuid-x:1:2001"
    tr.add_sample(tag, "entrance", -60, 0.0)
    assert tr.evaluate(tag, 0.0)[0]["type"] == "enter"

    # Challenger clearly stronger, all samples at one instant.
    for rssi in (-50, -51, -52):
        tr.add_sample(tag, "register", rssi, 10.0)
    events = []
    for _ in range(5):  # repeated evaluations of the same state
        events.extend(tr.evaluate(tag, 10.0))
    assert not any(e["type"] == "change" for e in events)
    assert tr.current_zone(tag) == "entrance"

    # A later, distinct evaluation round confirms the change.
    tr.add_sample(tag, "register", -50, 15.0)
    events = tr.evaluate(tag, 15.0)
    assert any(e["type"] == "change" for e in events)
    assert tr.current_zone(tag) == "register"


def test_duplicate_samples_do_not_bias_median():
    """Re-sent samples (identical ts/zone/rssi) are stored once, so a
    duplicated strong sample cannot drag its zone's median upward."""
    tr = ZoneTracker()
    tag = "uuid-x:1:2002"
    tr.add_sample(tag, "entrance", -60, 0.0)
    tr.add_sample(tag, "register", -50, 0.0)
    tr.add_sample(tag, "register", -90, 1.0)
    # register median is -70, so entrance (-60) is strongest.
    assert tr.strongest_zone(tag, 1.0) == "entrance"
    for _ in range(10):  # exact re-sends of the strong sample
        tr.add_sample(tag, "register", -50, 0.0)
    scores = tr.zone_scores(tag, 1.0)
    assert scores == {"entrance": -60.0, "register": -70.0}
    assert tr.strongest_zone(tag, 1.0) == "entrance"
