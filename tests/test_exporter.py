"""src/exporter.py の単体テスト（CSV履歴追記）。"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from src.exporter import CSV_HEADERS, append_history
from src.models import Condition, DiffEvent, Target


def test_append_history_creates_and_appends_csv(tmp_path: Path) -> None:
    """CSV初回作成時にヘッダーを書き込み、2回目以降は行を追記する。"""
    csv_file = tmp_path / "data" / "history.csv"
    target = Target(
        name="商品価格監視",
        url="https://example.invalid/book",
        type="html",
        selector_or_key="p.price_color",
        condition=Condition(mode="on_change"),
    )

    event1 = DiffEvent(
        target=target,
        old_value=None,
        new_value="£51.77",
        reason="初回取得",
        timestamp=datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc),
    )
    event2 = DiffEvent(
        target=target,
        old_value="£51.77",
        new_value="£49.99",
        reason="値の変化を検知",
        timestamp=datetime(2026, 12, 14, 1, 0, tzinfo=timezone.utc),
    )

    append_history(event1, csv_path=csv_file)
    append_history(event2, csv_path=csv_file)

    with csv_file.open("r", encoding="utf-8", newline="") as fp:
        rows = list(csv.reader(fp))

    assert len(rows) == 3
    assert tuple(rows[0]) == CSV_HEADERS
    assert rows[1] == [
        "2026-12-14T00:00:00+00:00",
        "商品価格監視",
        "",
        "£51.77",
        "https://example.invalid/book",
    ]
    assert rows[2] == [
        "2026-12-14T01:00:00+00:00",
        "商品価格監視",
        "£51.77",
        "£49.99",
        "https://example.invalid/book",
    ]
