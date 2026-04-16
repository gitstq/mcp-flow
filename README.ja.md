# 🎯 mcp-flow

**Python ネイティブ MCP ワークフローオーケストレーションエンジン** — YAML で AI エージェントパイプラインを構築・実行・スケールし、MCP プロトコルをネイティブサポート。

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9+-green.svg)](https://www.python.org/)
[![Version](https://img.shields.io/badge/version-1.0.0-blue.svg)](https://pypi.org/project/mcp-flow/)

🇨🇳 [简体中文](README.zh-CN.md) · 🇹🇼 [繁體中文](README.zh-TW.md) · 🇺🇸 [English](README.md) · 🇯🇵 [日本語](README.ja.md)

---

## 🎉 プロジェクト紹介

**mcp-flow** は AI エージェントのワークフロー向けに設計された Python ネイティブのオーケストレーションエンジンで、Model Context Protocol (MCP) に完全対応しています。複雑なマルチステップ AI タスクを簡潔な YAML 設定ファイルで記述し、実行順序、並行制御、エラー再試行、状態管理を自動処理します。

**一言で理解**：YAML でワークフローを書き、脚本のように AI エージェントをorchestrate。

### コア機能

| 機能 | 説明 |
|------|------|
| 🔗 **MCP ネイティブ** | MCP Server にネイティブ接続、ツールとリソースを自動検出 |
| 📋 **YAML 駆動** | 宣言的なワークフロー設定、Python コード不要 |
| ⚡ **並行実行** | 依存関係を自動分析、最大限の並行効率 |
| 🛡️ **フォールトトレランス** | 設定可能な指数バックオフ再試行 + タイムアウト制御 |
| 🔍 **オブザーバビリティ** | 構造化ログ、完全な実行レポート |
| 🌍 **多言語ドキュメント** | 中・英・日・繁の4言語対応 |

---

## ✨ コア機能

### 1. 6 種類のステップタイプ

```yaml
steps:
  - id: mcp_call      # MCP Server ツールを呼び出す
  - id: transform     # データ変換 / Python 式
  - id: condition     # 条件分岐
  - id: parallel      # 複数のサブステップを並行実行
  - id: loop          # コレクションのループ処理
  - id: subworkflow   # ネストされたサブワークフロー
```

### 2. 依存関係を意識したスケジューリング

```yaml
steps:
  - id: fetch_data      # 第1段階：依存なし
  - id: process         # fetch_data の完了を待つ
    depends_on: [fetch_data]
  - id: notify          # process の完了を待つ
    depends_on: [process]
```

### 3. 洗練されたフォールトトレランス

```yaml
retry:
  max_attempts: 3
  initial_delay: 1.0
  exponential_base: 2.0
  max_delay: 30.0

timeout:
  seconds: 60.0
```

---

## 🚀 クイックスタート

### インストール

```bash
# PyPI からインストール
pip install mcp-flow

# ソースからインストール
pip install git+https://github.com/gitstq/mcp-flow.git

# 開発モードでインストール
git clone https://github.com/gitstq/mcp-flow.git
cd mcp-flow
pip install -e ".[dev]"
```

### プロジェクトの初期化

```bash
mcp-flow init my-workflow
cd my-workflow
```

### 最初のワークフローを書く

```yaml
# workflow.yaml
name: hello-world
version: "1.0"
description: 私の最初の mcp-flow ワークフロー

variables:
  greeting: "こんにちは"
  target: "世界"

servers:
  - name: filesystem
    command: npx
    args: ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]

steps:
  - id: greet
    name: 挨拶を生成
    type: transform
    transform: "ctx['greeting'] + ', ' + ctx['target'] + '!'"
    output: message

  - id: save
    name: ファイルに保存
    type: mcp_call
    server: filesystem
    tool: write_file
    arguments:
      path: "/tmp/hello_mcp_flow.txt"
      content: "{{message}}"
    depends_on: [greet]
```

### 実行

```bash
# 標準実行
mcp-flow run workflow.yaml

# パラメータ付き
mcp-flow run workflow.yaml --var greeting="Hello" --var target="World"

# 検証モード（実行なし）
mcp-flow run workflow.yaml --dry-run

# JSON 出力
mcp-flow run workflow.yaml --output json
```

---

## 📖 詳細な使用方法

### ワークフロー構造

```yaml
name: workflow-name          # ワークフロー名（必須）
version: "1.0"              # バージョン
description: "..."          # 説明

variables:                   # グローバル変数
  key: value

retry:                       # グローバル再試行ポリシー
  max_attempts: 3
  initial_delay: 1.0
  exponential_base: 2.0

timeout:                     # グローバルタイムアウト（秒）
  seconds: 30.0

servers:                     # MCP Server 定義
  - name: server-name
    command: ...
    args: [...]
    transport: stdio

steps:                        # ワークフローステップ
  - id: step_id
    name: "ステップ名"
    type: mcp_call|transform|condition|parallel|loop|subworkflow
```

### ステップタイプの詳細

#### MCP Call（MCP ツール呼び出し）

```yaml
- id: call_mcp
  type: mcp_call
  server: filesystem
  tool: write_file
  arguments:
    path: "/tmp/out.txt"
    content: "{{message}}"
  output: mcp_result
  depends_on: [previous_step]
  retry:
    max_attempts: 3
```

#### Transform（データ変換）

```yaml
- id: transform_step
  type: transform
  transform: "ctx['input'].upper()"
  output: transformed
```

#### Condition（条件分岐）

```yaml
- id: check
  type: condition
  condition: "ctx['count'] > 10"
```

#### Parallel（並行実行）

```yaml
- id: parallel_block
  type: parallel
  steps:
    - id: p1
      type: transform
      transform: "ctx['data'][0]"
    - id: p2
      type: transform
      transform: "ctx['data'][1]"
```

#### Loop（ループ処理）

```yaml
- id: process_items
  type: loop
  loop_over: "items"
  loop_variable: "item"
  steps:
    - id: process_one
      type: transform
      transform: "ctx['item'] * 2"
```

### 式リファレンス

| 式 | 説明 | 例 |
|----|------|-----|
| `ctx['key']` | 変数値を取得 | `ctx['name']` |
| `ctx['obj']['field']` | ネストアクセス | `ctx['data']['id']` |
| `{{var}}` | テンプレート置換 | `{{base_url}}/api` |
| `"str".method()` | 文字列メソッド | `'hello'.upper()` |
| `a > b and c < d` | 論理演算 | `count > 0` |

---

## 💡 設計思想とロードマップ

### 設計原則

1. **YAML First**：すべての設定を YAML で宣言、複雑なワークフローも Python コード不要で定義可能
2. **プロトコル中立**：MCP プロトコルで各式 AI サービスに接続、最大互換性を維持
3. **軽量で埋め込み可能**：ゼロ外部依存（コアライブラリは httpx/anyio/PyYAML のみ）、どんな Python アプリにも埋め込み可能
4. **セキュリティ優先**：式評価は制限された名前空間で実行、危険な操作をブロック

### 今後のロードマップ

- [ ] **v1.1**：Webhook トリガー + HTTP API サービスモード
- [ ] **v1.2**：ビジュアルフローチャートエディタ（Web UI）
- [ ] **v1.3**：組み込み MCP Server 統合パッケージ
- [ ] **v2.0**：分散実行（マルチノード並行スケジューリング）
- [ ] プラグインシステム：カスタムステップタイププラグイン
- [ ] AI アシスト：自然言語から YAML ワークフロー設定を自動生成

---

## 📦 パッケージングとデプロイ

### Docker

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install -e .
ENTRYPOINT ["mcp-flow"]
```

```bash
docker build -t mcp-flow:latest .
docker run --rm mcp-flow:latest run workflow.yaml
```

---

## 🤝 コントリビュートガイド

あらゆる形でのコントリビュートを歓迎します！

- 🐛 バグ報告 → [GitHub Issues](https://github.com/gitstq/mcp-flow/issues)
- 💡 機能提案 → [GitHub Discussions](https://github.com/gitstq/mcp-flow/discussions)
- 📖 ドキュメントの改善 → PR を提交
- 🔧 コード貢献 → Fork + PR

詳細は [CONTRIBUTING.md](CONTRIBUTING.md) をご覧ください。

---

## 📄 オープンソースライセンス

本プロジェクトは [MIT License](LICENSE) でライセンスされています。
