"""src/main.py および設定読み込みの結合テスト。"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from unittest.mock import MagicMock

import httpx

from src.main import run_watch
from src.models import load_targets


def test_load_existing_targets_yaml() -> None:
    """配置済みの config/targets.yaml がエラーなく読み込める。"""
    targets = load_targets(Path("config/targets.yaml"))
    assert len(targets) == 3
    assert [t.type for t in targets] == ["json", "rss", "html"]


def test_run_watch_mixed_changed_unchanged_and_error(tmp_path: Path) -> None:
    """差分あり・差分なし・取得失敗が混在するケースを正しく処理できる。"""
    config_file = tmp_path / "targets.yaml"
    config_file.write_text(
        """targets:
  - name: "変化ありAPI"
    url: "https://example.invalid/changed"
    type: "json"
    selector_or_key: "price"
    condition:
      mode: "on_change"

  - name: "変化なしHTML"
    url: "https://example.invalid/same"
    type: "html"
    selector_or_key: "span.status"
    condition:
      mode: "on_change"

  - name: "キー欠損API"
    url: "https://example.invalid/missing"
    type: "json"
    selector_or_key: "rates.JPY"
    condition:
      mode: "on_change"
""",
        encoding="utf-8",
    )

    state_file = tmp_path / "state.json"
    state_file.write_text(
        json.dumps({"変化ありAPI": "100", "変化なしHTML": "OK"}, ensure_ascii=False),
        encoding="utf-8",
    )
    history_file = tmp_path / "history.csv"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/changed":
            return httpx.Response(200, json={"price": 150})
        if request.url.path == "/same":
            return httpx.Response(200, text='<span class="status">OK</span>')
        if request.url.path == "/missing":
            return httpx.Response(200, json={"rates": {}})
        return httpx.Response(404)

    mock_notifier = MagicMock()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        summary = run_watch(
            config_path=config_file,
            state_path=state_file,
            history_path=history_file,
            notifier=mock_notifier,
            client=client,
        )

    assert summary.checked == 3
    assert summary.notified == 1
    assert summary.errors == 1

    mock_notifier.send_event.assert_called_once()
    mock_notifier.send_error.assert_called_once()

    saved_state = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved_state == {"変化ありAPI": "150", "変化なしHTML": "OK"}

    with history_file.open("r", encoding="utf-8", newline="") as fp:
        rows = list(csv.reader(fp))
    assert len(rows) == 2
    assert rows[1][1] == "変化ありAPI"
    assert rows[1][2] == "100"
    assert rows[1][3] == "150"
