"""前回状態（state.json）の永続化と差分・条件判定モジュール。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from src.models import DiffEvent, Target

DEFAULT_STATE_PATH = Path("data/state.json")


def load_state(state_path: Path | str = DEFAULT_STATE_PATH) -> dict[str, str]:
    """前回値ファイル（state.json）を読み込む。存在しない場合は空辞書を返す。"""
    path = Path(state_path)
    if not path.exists():
        return {}

    with path.open("r", encoding="utf-8") as fp:
        data = json.load(fp)

    if not isinstance(data, dict):
        raise ValueError(f"state.json の形式が不正です（辞書型が必要）: {path}")

    return {str(k): str(v) for k, v in data.items()}


def save_state(state: dict[str, str], state_path: Path | str = DEFAULT_STATE_PATH) -> None:
    """最新状態を state.json へ保存する。"""
    path = Path(state_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fp:
        json.dump(state, fp, ensure_ascii=False, indent=2)


def evaluate_diff(
    target: Target,
    current_value: str,
    state: dict[str, str],
    *,
    now: datetime | None = None,
) -> DiffEvent | None:
    """前回値および設定条件と現在値を比較し、通知対象であればDiffEventを返す。"""
    previous_value = state.get(target.name)
    timestamp = now or datetime.now(timezone.utc).astimezone()
    condition = target.condition

    if condition.mode == "on_change":
        if previous_value is None:
            return DiffEvent(
                target=target,
                old_value=None,
                new_value=current_value,
                reason="初回取得",
                timestamp=timestamp,
            )
        if previous_value != current_value:
            return DiffEvent(
                target=target,
                old_value=previous_value,
                new_value=current_value,
                reason="値の変化を検知",
                timestamp=timestamp,
            )
        return None

    if condition.mode in {"threshold_below", "threshold_above"}:
        try:
            numeric_value = float(current_value)
        except ValueError as exc:
            raise ValueError(
                f"条件 '{condition.mode}' の評価対象が数値ではありません: {current_value!r}"
            ) from exc

        threshold = float(condition.value)  # type: ignore[arg-type]
        if condition.mode == "threshold_below" and numeric_value < threshold:
            return DiffEvent(
                target=target,
                old_value=previous_value,
                new_value=current_value,
                reason=f"閾値未満（< {threshold}）に一致",
                timestamp=timestamp,
            )
        if condition.mode == "threshold_above" and numeric_value > threshold:
            return DiffEvent(
                target=target,
                old_value=previous_value,
                new_value=current_value,
                reason=f"閾値超過（> {threshold}）に一致",
                timestamp=timestamp,
            )
        return None

    if condition.mode == "contains":
        expected = str(condition.value)
        if expected in current_value:
            return DiffEvent(
                target=target,
                old_value=previous_value,
                new_value=current_value,
                reason=f"キーワード '{expected}' を検出",
                timestamp=timestamp,
            )
        return None

    if condition.mode == "equals":
        expected = str(condition.value)
        if current_value == expected:
            return DiffEvent(
                target=target,
                old_value=previous_value,
                new_value=current_value,
                reason=f"指定値 '{expected}' と一致",
                timestamp=timestamp,
            )
        return None

    raise ValueError(f"未対応のcondition modeです: {condition.mode}")
