# -*- coding: utf-8 -*-
"""AppHub の個人フィルタ判定（roles / register_ids / min_priority）のテスト。"""
from app_hub import AppHub, ClientSubscription


def _hub():
    return AppHub(enabled=False)


def _payload(**over):
    base = {
        "priority": 50,
        "register_id": "1",
        "app_filters": {"roles": ["cashier"], "register_ids": []},
    }
    base.update(over)
    return base


def test_demo_mode_matches_everything():
    sub = ClientSubscription(client_id="c1", demo_mode=True, min_priority=99)
    assert _hub()._match(sub, _payload(priority=0)) is True


def test_min_priority():
    sub = ClientSubscription(client_id="c1", min_priority=60)
    assert _hub()._match(sub, _payload(priority=50)) is False
    assert _hub()._match(sub, _payload(priority=60)) is True


def test_roles_intersection():
    payload = _payload()
    assert _hub()._match(
        ClientSubscription(client_id="c1", roles={"manager"}), payload
    ) is False
    assert _hub()._match(
        ClientSubscription(client_id="c1", roles={"cashier"}), payload
    ) is True
    # クライアントが roles 未指定なら制限なし
    assert _hub()._match(ClientSubscription(client_id="c1"), payload) is True


def test_roles_rule_unrestricted():
    sub = ClientSubscription(client_id="c1", roles={"manager"})
    payload = _payload(app_filters={"roles": [], "register_ids": []})
    assert _hub()._match(sub, payload) is True


def test_register_ids_against_event_register():
    sub = ClientSubscription(client_id="c1", register_ids={"2"})
    assert _hub()._match(sub, _payload(register_id="1")) is False
    assert _hub()._match(sub, _payload(register_id="2")) is True


def test_register_ids_against_rule_filters_when_event_has_none():
    sub = ClientSubscription(client_id="c1", register_ids={"2"})
    hit = _payload(register_id=None,
                   app_filters={"roles": [], "register_ids": ["2"]})
    miss = _payload(register_id=None,
                    app_filters={"roles": [], "register_ids": ["3"]})
    free = _payload(register_id=None,
                    app_filters={"roles": [], "register_ids": []})
    assert _hub()._match(sub, hit) is True
    assert _hub()._match(sub, miss) is False
    assert _hub()._match(sub, free) is True
