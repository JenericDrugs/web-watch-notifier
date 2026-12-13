"""src/fetcher.py の単体テスト（正常系・タイムアウト・リトライ・キー欠損）。"""

from __future__ import annotations

import httpx
import pytest

from src.fetcher import FetchError, fetch_value
from src.models import Condition, Target


def _make_target(target_type: str, selector_or_key: str) -> Target:
    """テスト用のTargetインスタンスを生成する。"""
    return Target(
        name="テスト対象",
        url="https://example.invalid/resource",
        type=target_type,  # type: ignore[arg-type]
        selector_or_key=selector_or_key,
        condition=Condition(mode="on_change"),
    )


def test_fetch_json_success() -> None:
    """JSONレスポンスからネストされたキーの値を正常に抽出できる。"""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"rates": {"JPY": 152.35}})
    )
    target = _make_target("json", "rates.JPY")

    with httpx.Client(transport=transport) as client:
        value = fetch_value(target, client=client)

    assert value == "152.35"


def test_fetch_rss_success() -> None:
    """Atom/RSSフィードの先頭エントリから entry.title を正常に抽出できる。"""
    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>Python Releases</title>
      <entry>
        <title>Python 3.12.11</title>
        <id>tag:example,2026:1</id>
      </entry>
      <entry>
        <title>Python 3.12.10</title>
        <id>tag:example,2026:0</id>
      </entry>
    </feed>
    """
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=atom_xml))
    target = _make_target("rss", "entry.title")

    with httpx.Client(transport=transport) as client:
        value = fetch_value(target, client=client)

    assert value == "Python 3.12.11"


def test_fetch_html_success() -> None:
    """HTMLレスポンスからCSSセレクタに一致するテキストを正常に抽出できる。"""
    html = '<html><body><p class="price_color">  £51.77  </p></body></html>'
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=html))
    target = _make_target("html", "p.price_color")

    with httpx.Client(transport=transport) as client:
        value = fetch_value(target, client=client)

    assert value == "£51.77"


def test_fetch_timeout_retries_with_exponential_backoff() -> None:
    """タイムアウト時に指数バックオフで最大3回リトライし、超過後FetchErrorを送出する。"""
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("timed out", request=request)

    transport = httpx.MockTransport(handler)
    target = _make_target("json", "rates.JPY")

    with httpx.Client(transport=transport) as client:
        with pytest.raises(FetchError, match="最大リトライ回数"):
            fetch_value(
                target,
                client=client,
                max_retries=3,
                backoff_base=1.0,
                sleep_func=sleeps.append,
            )

    assert attempts == 4  # 初回 + リトライ3回
    assert sleeps == [1.0, 2.0, 4.0]


def test_fetch_recovers_after_transient_timeout() -> None:
    """一時的なタイムアウト後にリトライで成功できる。"""
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise httpx.ConnectTimeout("temporary timeout", request=request)
        return httpx.Response(200, json={"rates": {"JPY": 150.0}})

    transport = httpx.MockTransport(handler)
    target = _make_target("json", "rates.JPY")

    with httpx.Client(transport=transport) as client:
        value = fetch_value(
            target,
            client=client,
            max_retries=3,
            backoff_base=0.5,
            sleep_func=sleeps.append,
        )

    assert value == "150.0"
    assert attempts == 3
    assert sleeps == [0.5, 1.0]


def test_fetch_json_missing_key_raises_without_retry() -> None:
    """JSONのキーが欠損している場合、リトライせずFetchErrorを送出する。"""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(200, json={"rates": {"EUR": 0.92}})

    transport = httpx.MockTransport(handler)
    target = _make_target("json", "rates.JPY")

    with httpx.Client(transport=transport) as client:
        with pytest.raises(FetchError, match="欠損キー: 'JPY'"):
            fetch_value(target, client=client, sleep_func=lambda _: None)

    assert attempts == 1


def test_fetch_rss_missing_key_raises_fetch_error() -> None:
    """RSSエントリに指定キーが存在しない場合、FetchErrorを送出する。"""
    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry><title>Release 1</title></entry>
    </feed>
    """
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=atom_xml))
    target = _make_target("rss", "entry.nonexistent_field")

    with httpx.Client(transport=transport) as client:
        with pytest.raises(FetchError, match="nonexistent_field"):
            fetch_value(target, client=client)


def test_fetch_html_missing_selector_raises_fetch_error() -> None:
    """HTMLにCSSセレクタ一致要素がない場合、FetchErrorを送出する。"""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, text="<html><body><div>no price</div></body></html>")
    )
    target = _make_target("html", "p.price_color")

    with httpx.Client(transport=transport) as client:
        with pytest.raises(FetchError, match="一致する要素が見つかりません"):
            fetch_value(target, client=client)
