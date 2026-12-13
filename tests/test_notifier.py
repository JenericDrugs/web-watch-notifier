"""src/notifier.py の単体テスト（Discord Webhook Embed通知・エラー通知）。"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
import pytest

from src.models import Condition, DiffEvent, Target
from src.notifier import COLOR_ERROR, COLOR_EVENT, DiscordNotifier, NotifierError


def _sample_target() -> Target:
    """テスト用のTargetを作成する。"""
    return Target(
        name="USD/JPY 監視",
        url="https://example.invalid/rates",
        type="json",
        selector_or_key="rates.JPY",
        condition=Condition(mode="threshold_below", value=160.0),
    )


def test_send_event_posts_discord_embed() -> None:
    """差分イベントがEmbed形式でWebhookへPOSTされる。"""
    captured: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(204)

    target = _sample_target()
    event = DiffEvent(
        target=target,
        old_value="161.2",
        new_value="158.4",
        reason="閾値未満（< 160.0）に一致",
        timestamp=datetime(2026, 12, 14, 1, 0, tzinfo=timezone.utc),
    )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        notifier = DiscordNotifier(
            webhook_url="https://discord.invalid/api/webhooks/mock/token",
            client=client,
            load_env=False,
        )
        notifier.send_event(event)

    assert len(captured) == 1
    embeds = captured[0]["embeds"]
    assert isinstance(embeds, list)
    embed = embeds[0]
    assert embed["color"] == COLOR_EVENT
    assert "USD/JPY 監視" in embed["title"]
    assert embed["url"] == target.url
    field_map = {f["name"]: f["value"] for f in embed["fields"]}
    assert field_map["旧値"] == "161.2"
    assert field_map["新値"] == "158.4"


def test_send_error_posts_error_embed() -> None:
    """取得失敗時のエラー通知が赤色Embed形式でPOSTされる。"""
    captured: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(204)

    target = _sample_target()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        notifier = DiscordNotifier(
            webhook_url="https://discord.invalid/api/webhooks/mock/token",
            client=client,
            load_env=False,
        )
        notifier.send_error(target, "タイムアウトが発生しました")

    assert len(captured) == 1
    embed = captured[0]["embeds"][0]  # type: ignore[index]
    assert embed["color"] == COLOR_ERROR
    assert "監視エラー" in embed["title"]
    field_map = {f["name"]: f["value"] for f in embed["fields"]}
    assert "タイムアウト" in field_map["エラー内容"]


def test_send_without_webhook_url_raises_notifier_error() -> None:
    """Webhook URL未設定時にNotifierErrorを送出する。"""
    notifier = DiscordNotifier(webhook_url=None, load_env=False)
    with pytest.raises(NotifierError, match="DISCORD_WEBHOOK_URL"):
        notifier.send_error(_sample_target(), "error")


def test_send_http_error_raises_notifier_error() -> None:
    """Webhookが4xx/5xxを返した際にNotifierErrorを送出する。"""
    transport = httpx.MockTransport(lambda request: httpx.Response(500))
    with httpx.Client(transport=transport) as client:
        notifier = DiscordNotifier(
            webhook_url="https://discord.invalid/api/webhooks/mock/token",
            client=client,
            load_env=False,
        )
        with pytest.raises(NotifierError, match="HTTP 500"):
            notifier.send_error(_sample_target(), "error")
