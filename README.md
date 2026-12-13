# web-watch-notifier

Python 3.12 製の **Web・API 定期監視＆差分通知ツール** です。  
YAML で定義した JSON API・RSS/Atom フィード・HTML ページを定期的に取得し、前回値との差分または条件一致を検知した際のみ **Discord Webhook（Embed 形式）** へ通知し、履歴を CSV に記録します。
https://github.com/user-attachments/assets/ed45d8b7-e294-4251-9766-7da1a5de5aad
## 主な機能

- **多様な監視ソースに対応**: `json`（ドット区切りキー）、`rss`（RSS/Atom フィード）、`html`（CSS セレクタ）
- **堅牢な取得処理**: `httpx` を使用し、タイムアウト 10 秒・指数バックオフ付き最大 3 回リトライを実装
- **差分・条件判定**: `data/state.json` と比較し、変化検知（`on_change`）や閾値・文字列条件（`threshold_below`, `threshold_above`, `contains`, `equals`）一致時のみイベントを発火
- **Discord Embed 通知**: 差分・条件一致通知に加え、取得失敗時には赤色 Embed でエラー通知を送信
- **CSV 履歴出力**: 検知したイベント（日時・対象名・旧値・新値・URL）を `data/history.csv` へ自動追記
- **GitHub Actions 対応**: `.github/workflows/watch.yml` による定期実行・状態自動保存

## ディレクトリ構成

```text
web-watch-notifier/
├── .github/workflows/
│   └── watch.yml             # 定期監視用 GitHub Actions ワークフロー
├── config/
│   ├── targets.example.yaml  # 監視対象設定のサンプル
│   └── targets.yaml          # 監視対象設定ファイル
├── data/                     # 実行時に自動生成
│   ├── state.json            # 前回取得値の保存ファイル
│   └── history.csv           # 検知履歴 CSV
├── src/
│   ├── __init__.py
│   ├── models.py             # データモデル・YAML 設定ローダー
│   ├── fetcher.py            # HTTP 取得（リトライ付き）・値抽出
│   ├── diff.py               # state.json 永続化・差分/条件判定
│   ├── notifier.py           # Discord Webhook Embed 通知
│   ├── exporter.py           # history.csv 追記出力
│   └── main.py               # CLI エントリーポイント
├── tests/                    # pytest テストスイート（モック使用）
├── .env.example              # 環境変数テンプレート
├── .gitignore
├── pyproject.toml
├── requirements.txt
└── README.md
```

## セットアップ

### 1. 仮想環境の作成と依存パッケージのインストール

```bash
python -m venv .venv
# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. 環境変数の設定

`.env.example` をコピーして `.env` を作成し、Discord の Webhook URL を設定します。

```bash
cp .env.example .env
```

```env
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/YOUR_WEBHOOK_ID/YOUR_WEBHOOK_TOKEN
```

> **注意**: `.env` は `.gitignore` で除外されています。Webhook URL や API キーをコードやリポジトリへ直接コミットしないでください。

### 3. 監視対象の設定（`config/targets.yaml`）

```yaml
targets:
  - name: "USD/JPY 為替レート監視（API例）"
    url: "https://api.frankfurter.dev/v1/latest?from=USD&to=JPY"
    type: "json"
    selector_or_key: "rates.JPY"
    condition:
      mode: "threshold_below"
      value: 160.0

  - name: "Python 公式リリース監視（RSS/Atom例）"
    url: "https://github.com/python/cpython/releases.atom"
    type: "rss"
    selector_or_key: "entry.title"
    condition:
      mode: "on_change"

  - name: "商品価格監視デモ（HTML例）"
    url: "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    type: "html"
    selector_or_key: "p.price_color"
    condition:
      mode: "on_change"
```

#### 対応している `condition.mode`

| mode | 説明 | `value` の指定 |
| --- | --- | --- |
| `on_change` | 初回取得または前回値から変化したときに通知 | 不要 |
| `threshold_below` | 取得値（数値）が `value` 未満のときに通知 | 必須（数値） |
| `threshold_above` | 取得値（数値）が `value` を超えたときに通知 | 必須（数値） |
| `contains` | 取得値に文字列 `value` が含まれるときに通知 | 必須（文字列） |
| `equals` | 取得値が文字列 `value` と一致したときに通知 | 必須（文字列） |

## 使い方

### 監視の実行

```bash
python -m src.main
```

通知を送信せずに動作確認だけ行いたい場合は `--dry-run` オプションを使用します。

```bash
python -m src.main --dry-run
```

主なオプション:

- `--config`: 監視対象 YAML ファイルのパス（デフォルト: `config/targets.yaml`）
- `--state`: 前回状態 JSON のパス（デフォルト: `data/state.json`）
- `--history`: 履歴 CSV のパス（デフォルト: `data/history.csv`）
- `--dry-run`: Discord 通知を送らずに取得・差分判定・履歴記録のみ実行

## テストの実行

`tests/` 配下には外部通信を行わないモックベースの pytest が含まれています（正常系・タイムアウト/リトライ・キー欠損・差分なし等）。

```bash
pytest -v
```

## GitHub Actions での定期実行

1. GitHub リポジトリの **Settings > Secrets and variables > Actions** を開く
2. **New repository secret** から `DISCORD_WEBHOOK_URL` を登録する
3. `.github/workflows/watch.yml` により毎時 0 分（UTC）に自動実行されます（Actions タブから `workflow_dispatch` で手動実行も可能）
