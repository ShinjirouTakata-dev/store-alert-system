# -*- coding: utf-8 -*-
"""SQLMonitor の detect_on_cross（エッジ検出）のテスト。DB は使わない。"""


from monitors import SQLMonitor

CONN = {"id": "db1", "connection_string": "dummy"}


def _count_monitor(fired, values):
    rule = {
        "id": "cnt",
        "enabled": True,
        "source": {
            "type": "sql", "connection_id": "db1", "mode": "count",
            "sql": "SELECT COUNT(*)", "operator": ">=", "threshold": 5,
            "detect_on_cross": True,
        },
    }
    mon = SQLMonitor(CONN, [rule], lambda ctx: fired.append(ctx))
    mon._conn = object()  # _connect を踏まないためのダミー
    it = iter(values)
    mon._query = lambda sql: [(next(it),)]
    return mon


def test_count_fires_only_on_crossing():
    fired = []
    mon = _count_monitor(fired, [3, 5, 7, 2, 6])
    rule = mon.rules[0]
    for _ in range(5):
        mon._check_count_rule(rule)
    assert [c["count"] for c in fired] == [5, 6]


def _column_monitor(fired, rows_seq):
    rule = {
        "id": "col",
        "enabled": True,
        "source": {
            "type": "sql", "connection_id": "db1", "mode": "column",
            "table": "CashDrawer", "column": "CoinAmount",
            "operator": "<", "threshold": 50,
            "register_id_column": "RegisterId",
            "detect_on_cross": True,
        },
    }
    mon = SQLMonitor(CONN, [rule], lambda ctx: fired.append(ctx))
    mon._conn = object()
    it = iter(rows_seq)
    mon._query = lambda sql: next(it)
    return mon


def test_column_fires_only_on_crossing_down():
    fired = []
    seq = [
        [(1, 80)],   # 初回は発火しない（prev なし）
        [(1, 40)],   # 閾値を下に跨いだ → 発火
        [(1, 30)],   # 条件継続 → 発火しない
        [(1, 90)],   # 回復 → 発火しない
        [(1, 20)],   # 再度跨いだ → 発火
    ]
    mon = _column_monitor(fired, seq)
    rule = mon.rules[0]
    for _ in range(5):
        mon._check_column_rule(rule)
    assert [c["value"] for c in fired] == [40, 20]
    assert all(c["register_id"] == 1 for c in fired)
