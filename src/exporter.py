"""監視イベントの履歴をCSVファイルへ追記するモジュール。"""

from __future__ import annotations

import csv
from pathlib import Path

from src.models import DiffEvent

DEFAULT_HISTORY_PATH = Path("data/history.csv")
CSV_HEADERS = ("timestamp", "name", "old_value", "new_value", "url")


def append_history(
    event: DiffEvent,
    csv_path: Path | str = DEFAULT_HISTORY_PATH,
) -> None:
    """差分イベントをCSVファイルへ追記する。初回作成時はヘッダー行を出力する。"""
    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_header = not path.exists() or path.stat().st_size == 0

    with path.open("a", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp)
        if needs_header:
            writer.writerow(CSV_HEADERS)
        writer.writerow(
            [
                event.timestamp.isoformat(),
                event.target.name,
                event.old_value if event.old_value is not None else "",
                event.new_value,
                event.target.url,
            ]
        )
