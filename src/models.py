"""監視対象・条件・差分イベントのデータモデルと設定ローダー。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import yaml

TargetType = Literal["rss", "json", "html"]
ConditionMode = Literal[
    "on_change",
    "threshold_below",
    "threshold_above",
    "contains",
    "equals",
]

VALID_TARGET_TYPES: frozenset[str] = frozenset({"rss", "json", "html"})
VALID_CONDITION_MODES: frozenset[str] = frozenset(
    {"on_change", "threshold_below", "threshold_above", "contains", "equals"}
)


@dataclass(frozen=True, slots=True)
class Condition:
    """監視イベントの発火条件。"""

    mode: ConditionMode = "on_change"
    value: float | str | None = None


@dataclass(frozen=True, slots=True)
class Target:
    """監視対象の定義。"""

    name: str
    url: str
    type: TargetType
    selector_or_key: str
    condition: Condition


@dataclass(frozen=True, slots=True)
class DiffEvent:
    """差分検知または条件一致時に生成されるイベント。"""

    target: Target
    old_value: str | None
    new_value: str
    reason: str
    timestamp: datetime


def _parse_condition(raw: Any) -> Condition:
    """YAMLのcondition定義をConditionオブジェクトへ変換する。"""
    if raw is None:
        return Condition(mode="on_change")
    if isinstance(raw, str):
        if raw not in VALID_CONDITION_MODES:
            raise ValueError(f"未対応のcondition modeです: {raw}")
        return Condition(mode=raw)  # type: ignore[arg-type]
    if not isinstance(raw, dict):
        raise ValueError(f"conditionはマッピング形式で指定してください: {raw!r}")

    mode = raw.get("mode", "on_change")
    if not isinstance(mode, str) or mode not in VALID_CONDITION_MODES:
        raise ValueError(f"未対応のcondition modeです: {mode!r}")

    value = raw.get("value")
    if mode in {"threshold_below", "threshold_above"}:
        if value is None:
            raise ValueError(f"condition mode '{mode}' には value の指定が必要です。")
        try:
            value = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"condition value を数値に変換できません: {value!r}") from exc
    elif mode in {"contains", "equals"}:
        if value is None:
            raise ValueError(f"condition mode '{mode}' には value の指定が必要です。")
        value = str(value)

    return Condition(mode=mode, value=value)  # type: ignore[arg-type]


def load_targets(config_path: Path | str = Path("config/targets.yaml")) -> list[Target]:
    """YAML設定ファイルから監視対象リストを読み込む。"""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"設定ファイルが見つかりません: {path}")

    with path.open("r", encoding="utf-8") as fp:
        data = yaml.safe_load(fp) or {}

    raw_targets = data.get("targets")
    if not isinstance(raw_targets, list):
        raise ValueError("設定ファイルに 'targets' リストが定義されていません。")

    targets: list[Target] = []
    for index, item in enumerate(raw_targets):
        if not isinstance(item, dict):
            raise ValueError(f"targets[{index}] はマッピング形式で指定してください。")

        for required in ("name", "url", "type", "selector_or_key"):
            if not item.get(required):
                raise ValueError(f"targets[{index}] に必須項目 '{required}' が不足しています。")

        target_type = str(item["type"]).lower()
        if target_type not in VALID_TARGET_TYPES:
            raise ValueError(f"targets[{index}] の type が不正です: {target_type!r}")

        targets.append(
            Target(
                name=str(item["name"]),
                url=str(item["url"]),
                type=target_type,  # type: ignore[arg-type]
                selector_or_key=str(item["selector_or_key"]),
                condition=_parse_condition(item.get("condition")),
            )
        )

    return targets
