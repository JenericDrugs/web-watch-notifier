"""Discord Webhook によるEmbed通知モジュール。"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import httpx
from dotenv import load_dotenv

from src.models import DiffEvent, Target

COLOR_EVENT = 0x2ECC71
COLOR_ERROR = 0xE74C3C
MAX_FIELD_LENGTH = 1000
DEFAULT_WEBHOOK_TIMEOUT = 10.0


class NotifierError(Exception):
    """Discord通知の送信または設定に失敗した際の例外。"""


def _truncate(text: str, limit: int = MAX_FIELD_LENGTH) -> str:
    """Discord Embedフィールドの上限に合わせて文字列を切り詰める。"""
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


class DiscordNotifier:
    """Discord WebhookへEmbed形式で差分通知・エラー通知を送信するクライアント。"""

    def __init__(
        self,
        webhook_url: str | None = None,
        *,
        timeout: float = DEFAULT_WEBHOOK_TIMEOUT,
        client: httpx.Client | None = None,
        load_env: bool = True,
    ) -> None:
        if webhook_url is None and load_env:
            load_dotenv()
            webhook_url = os.getenv("DISCORD_WEBHOOK_URL")

        self.webhook_url = webhook_url
        self.timeout = timeout
        self._client = client

    def build_event_payload(self, event: DiffEvent) -> dict[str, Any]:
        """差分・条件一致イベント用のDiscord Embedペイロードを構築する。"""
        old_display = event.old_value if event.old_value is not None else "(初回)"
        return {
            "embeds": [
                {
                    "title": f"🔔 監視通知: {event.target.name}",
                    "url": event.target.url,
                    "color": COLOR_EVENT,
                    "fields": [
                        {"name": "種別", "value": event.target.type.upper(), "inline": True},
                        {"name": "判定理由", "value": _truncate(event.reason), "inline": True},
                        {"name": "旧値", "value": _truncate(old_display), "inline": False},
                        {"name": "新値", "value": _truncate(event.new_value), "inline": False},
                    ],
                    "timestamp": event.timestamp.isoformat(),
                    "footer": {"text": "web-watch-notifier"},
                }
            ]
        }

    def build_error_payload(
        self,
        target: Target,
        error_message: str,
        *,
        timestamp: datetime | None = None,
    ) -> dict[str, Any]:
        """取得失敗・エラー発生用のDiscord Embedペイロードを構築する。"""
        occurred_at = timestamp or datetime.now(timezone.utc).astimezone()
        return {
            "embeds": [
                {
                    "title": f"⚠️ 監視エラー: {target.name}",
                    "url": target.url,
                    "color": COLOR_ERROR,
                    "fields": [
                        {"name": "種別", "value": target.type.upper(), "inline": True},
                        {"name": "エラー内容", "value": _truncate(error_message), "inline": False},
                    ],
                    "timestamp": occurred_at.isoformat(),
                    "footer": {"text": "web-watch-notifier"},
                }
            ]
        }

    def _post(self, payload: dict[str, Any]) -> None:
        """Webhook URLへJSONペイロードをPOSTする。"""
        if not self.webhook_url:
            raise NotifierError(
                "DISCORD_WEBHOOK_URL が設定されていません。.env または環境変数を確認してください。"
            )

        owns_client = self._client is None
        http_client = self._client or httpx.Client(timeout=self.timeout)
        try:
            response = http_client.post(self.webhook_url, json=payload, timeout=self.timeout)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise NotifierError(
                f"Discord Webhook送信に失敗しました（HTTP {exc.response.status_code}）。"
            ) from exc
        except httpx.RequestError as exc:
            raise NotifierError(f"Discord Webhookへの接続に失敗しました: {exc}") from exc
        finally:
            if owns_client:
                http_client.close()

    def send_event(self, event: DiffEvent) -> None:
        """差分・条件一致イベントをDiscordへ通知する。"""
        self._post(self.build_event_payload(event))

    def send_error(
        self,
        target: Target,
        error_message: str,
        *,
        timestamp: datetime | None = None,
    ) -> None:
        """監視対象の取得エラーをDiscordへ通知する。"""
        self._post(self.build_error_payload(target, error_message, timestamp=timestamp))
