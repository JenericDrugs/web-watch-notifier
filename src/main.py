"""Web・API定期監視＆差分通知ツールのエントリーポイント。"""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass
from pathlib import Path

import httpx

from src.diff import DEFAULT_STATE_PATH, evaluate_diff, load_state, save_state
from src.exporter import DEFAULT_HISTORY_PATH, append_history
from src.fetcher import FetchError, fetch_value
from src.models import Target, load_targets
from src.notifier import DiscordNotifier, NotifierError

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class WatchSummary:
    """1回の監視実行結果サマリー。"""

    checked: int = 0
    notified: int = 0
    errors: int = 0


def run_watch(
    *,
    config_path: Path | str = Path("config/targets.yaml"),
    state_path: Path | str = DEFAULT_STATE_PATH,
    history_path: Path | str = DEFAULT_HISTORY_PATH,
    notifier: DiscordNotifier | None = None,
    client: httpx.Client | None = None,
    dry_run: bool = False,
) -> WatchSummary:
    """全監視対象をチェックし、差分通知・CSV追記・状態保存を行う。"""
    targets: list[Target] = load_targets(config_path)
    state = load_state(state_path)
    active_notifier = notifier or DiscordNotifier()
    summary = WatchSummary()

    owns_client = client is None
    http_client = client or httpx.Client()
    try:
        for target in targets:
            summary.checked += 1
            try:
                current_value = fetch_value(target, client=http_client)
                event = evaluate_diff(target, current_value, state)
            except (FetchError, ValueError) as exc:
                summary.errors += 1
                logger.error("監視対象 '%s' の処理に失敗しました: %s", target.name, exc)
                if not dry_run:
                    try:
                        active_notifier.send_error(target, str(exc))
                    except NotifierError as notify_exc:
                        logger.error("エラー通知の送信にも失敗しました: %s", notify_exc)
                continue

            state[target.name] = current_value

            if event is None:
                logger.info("差分・条件一致なし: %s (値=%s)", target.name, current_value)
                continue

            logger.info(
                "イベント検知: %s (%s -> %s, 理由=%s)",
                target.name,
                event.old_value,
                event.new_value,
                event.reason,
            )
            append_history(event, csv_path=history_path)
            if not dry_run:
                try:
                    active_notifier.send_event(event)
                except NotifierError as notify_exc:
                    summary.errors += 1
                    logger.error("Discord通知の送信に失敗しました: %s", notify_exc)
                    continue
            summary.notified += 1
    finally:
        if owns_client:
            http_client.close()

    save_state(state, state_path=state_path)
    return summary


def build_parser() -> argparse.ArgumentParser:
    """CLI引数パーサーを構築する。"""
    parser = argparse.ArgumentParser(
        prog="web-watch-notifier",
        description="Web・API定期監視＆差分通知ツール",
    )
    parser.add_argument(
        "--config",
        default="config/targets.yaml",
        help="監視対象YAMLファイルのパス（デフォルト: config/targets.yaml）",
    )
    parser.add_argument(
        "--state",
        default=str(DEFAULT_STATE_PATH),
        help="前回状態JSONファイルのパス（デフォルト: data/state.json）",
    )
    parser.add_argument(
        "--history",
        default=str(DEFAULT_HISTORY_PATH),
        help="履歴CSVファイルのパス（デフォルト: data/history.csv）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Discordへの通知を送信せずに取得・差分判定・履歴記録のみ実行する",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLIエントリーポイント。"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = build_parser().parse_args(argv)
    summary = run_watch(
        config_path=args.config,
        state_path=args.state,
        history_path=args.history,
        dry_run=args.dry_run,
    )
    logger.info(
        "監視完了: 対象=%d件, 通知=%d件, エラー=%d件",
        summary.checked,
        summary.notified,
        summary.errors,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
