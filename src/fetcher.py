"""HTTPリクエストによる監視対象データの取得・抽出モジュール。"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import feedparser
import httpx
from bs4 import BeautifulSoup

from src.models import Target

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_BASE = 1.0
DEFAULT_USER_AGENT = "web-watch-notifier/0.1"
RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


class FetchError(Exception):
    """監視対象からのデータ取得または抽出に失敗した際の例外。"""


def _extract_nested_value(data: Any, key_path: str) -> Any:
    """ドット区切りのキーパスを用いて辞書・リストから値を取得する。"""
    current: Any = data
    for segment in key_path.split("."):
        if isinstance(current, dict):
            if segment not in current:
                raise FetchError(f"キー '{key_path}' が見つかりません（欠損キー: '{segment}'）。")
            current = current[segment]
        elif isinstance(current, list):
            try:
                index = int(segment)
                current = current[index]
            except (ValueError, IndexError) as exc:
                raise FetchError(
                    f"キー '{key_path}' のリストインデックス '{segment}' が不正です。"
                ) from exc
        else:
            raise FetchError(
                f"キー '{key_path}' を辿れません（'{segment}' の親が非コンテナ型です）。"
            )
    if current is None:
        raise FetchError(f"キー '{key_path}' の値が null です。")
    return current


def _extract_from_json(response: httpx.Response, key_path: str) -> str:
    """JSONレスポンスからドット区切りキーの値を抽出する。"""
    try:
        payload = response.json()
    except ValueError as exc:
        raise FetchError(f"JSONのパースに失敗しました: {exc}") from exc
    value = _extract_nested_value(payload, key_path)
    return str(value)


def _extract_from_rss(response: httpx.Response, key_path: str) -> str:
    """RSS/Atomフィードの先頭エントリから指定キーの値を抽出する。"""
    feed = feedparser.parse(response.text)
    entries = feed.get("entries") or []
    if not entries:
        raise FetchError("RSS/Atomフィードにエントリが存在しません。")

    normalized_key = key_path[len("entry.") :] if key_path.startswith("entry.") else key_path
    first_entry = entries[0]
    value = _extract_nested_value(dict(first_entry), normalized_key)
    return str(value).strip()


def _extract_from_html(response: httpx.Response, selector: str) -> str:
    """HTMLレスポンスからCSSセレクタに一致する最初の要素のテキストを抽出する。"""
    soup = BeautifulSoup(response.text, "html.parser")
    element = soup.select_one(selector)
    if element is None:
        raise FetchError(f"CSSセレクタ '{selector}' に一致する要素が見つかりません。")
    text = element.get_text(strip=True)
    if not text:
        raise FetchError(f"CSSセレクタ '{selector}' の要素テキストが空です。")
    return text


def _request_with_retry(
    url: str,
    client: httpx.Client,
    *,
    timeout: float,
    max_retries: int,
    backoff_base: float,
    sleep_func: Callable[[float], None],
) -> httpx.Response:
    """タイムアウトと指数バックオフ付きリトライでHTTP GETを実行する。"""
    last_error: Exception | None = None
    headers = {"User-Agent": DEFAULT_USER_AGENT}

    for attempt in range(max_retries + 1):
        try:
            response = client.get(url, timeout=timeout, headers=headers, follow_redirects=True)
            response.raise_for_status()
            return response
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            last_error = exc
            if status_code not in RETRYABLE_STATUS_CODES or attempt >= max_retries:
                raise FetchError(f"HTTPエラー（ステータス {status_code}）: {url}") from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            last_error = exc
            if attempt >= max_retries:
                raise FetchError(
                    f"リクエストが最大リトライ回数（{max_retries}回）を超えて失敗しました: {exc}"
                ) from exc

        delay = backoff_base * (2**attempt)
        logger.warning(
            "取得失敗のため %.1f 秒後にリトライします (%d/%d): %s (%s)",
            delay,
            attempt + 1,
            max_retries,
            url,
            last_error,
        )
        sleep_func(delay)

    raise FetchError(f"データ取得に失敗しました: {last_error}")


def fetch_value(
    target: Target,
    client: httpx.Client | None = None,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_retries: int = DEFAULT_MAX_RETRIES,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    sleep_func: Callable[[float], None] = time.sleep,
) -> str:
    """監視対象から最新値を取得して文字列として返す。"""
    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout)
    try:
        response = _request_with_retry(
            target.url,
            http_client,
            timeout=timeout,
            max_retries=max_retries,
            backoff_base=backoff_base,
            sleep_func=sleep_func,
        )
    finally:
        if owns_client:
            http_client.close()

    if target.type == "json":
        return _extract_from_json(response, target.selector_or_key)
    if target.type == "rss":
        return _extract_from_rss(response, target.selector_or_key)
    if target.type == "html":
        return _extract_from_html(response, target.selector_or_key)

    raise FetchError(f"未対応のターゲット種別です: {target.type}")
