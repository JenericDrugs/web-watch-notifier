"""src/diff.py の単体テスト（差分検知・条件一致・差分なし・state永続化）。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.diff import evaluate_diff, load_state, save_state
from src.models import Condition, Target


def _make_target(mode: str = "on_change", value: float | str | None = None) -> Target:
    """テスト用のTargetを作成する。"""
    return Target(
        name="価格監視",
        url="https://example.invalid/item",
        type="json",
        selector_or_key="price",
        condition=Condition(mode=mode, value=value),  # type: ignore[arg-type]
    )


def test_evaluate_diff_on_change_initial_and_changed() -> None:
    """on_changeモードで初回取得と値変更時にイベントが返る。"""
    target = _make_target("on_change")
    now = datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc)

    initial_event = evaluate_diff(target, "100", {}, now=now)
    assert initial_event is not None
    assert initial_event.old_value is None
    assert initial_event.new_value == "100"

    changed_event = evaluate_diff(target, "120", {"価格監視": "100"}, now=now)
    assert changed_event is not None
    assert changed_event.old_value == "100"
    assert changed_event.new_value == "120"


def test_evaluate_diff_on_change_no_diff_returns_none() -> None:
    """on_changeモードで前回値と同一ならNoneを返す（差分なし）。"""
    target = _make_target("on_change")
    event = evaluate_diff(target, "100", {"価格監視": "100"})
    assert event is None


def test_evaluate_diff_threshold_below_match_and_no_match() -> None:
    """threshold_belowモードで閾値未満ならイベントを返し、以上ならNoneを返す。"""
    target = _make_target("threshold_below", 160.0)

    matched = evaluate_diff(target, "155.5", {"価格監視": "161.0"})
    assert matched is not None
    assert matched.old_value == "161.0"
    assert matched.new_value == "155.5"
    assert "閾値未満" in matched.reason

    not_matched = evaluate_diff(target, "160.0", {"価格監視": "161.0"})
    assert not_matched is None


def test_evaluate_diff_threshold_above_and_contains() -> None:
    """threshold_aboveおよびcontains条件が正しく評価される。"""
    above_target = _make_target("threshold_above", 100.0)
    assert evaluate_diff(above_target, "105.0", {}) is not None
    assert evaluate_diff(above_target, "99.0", {}) is None

    contains_target = _make_target("contains", "在庫あり")
    assert evaluate_diff(contains_target, "現在、在庫ありです", {}) is not None
    assert evaluate_diff(contains_target, "売り切れ", {}) is None


def test_evaluate_diff_threshold_non_numeric_raises_value_error() -> None:
    """数値条件に数値でない文字列が渡された場合ValueErrorを送出する。"""
    target = _make_target("threshold_below", 160.0)
    with pytest.raises(ValueError, match="数値ではありません"):
        evaluate_diff(target, "N/A", {})


def test_load_and_save_state(tmp_path: Path) -> None:
    """state.json の読み込み・保存が正しく動作する。"""
    state_file = tmp_path / "data" / "state.json"
    assert load_state(state_file) == {}

    save_state({"target_a": "123", "target_b": "v1.0"}, state_file)
    assert load_state(state_file) == {"target_a": "123", "target_b": "v1.0"}
