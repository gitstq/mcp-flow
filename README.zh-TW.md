# 🎯 mcp-flow

**Python 原生 MCP 工作流編排引擎** — 用 YAML 構建、運行和擴展 AI Agent 管道，原生支援 MCP 協定。

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9+-green.svg)](https://www.python.org/)
[![Version](https://img.shields.io/badge/version-1.0.0-blue.svg)](https://pypi.org/project/mcp-flow/)

🇨🇳 [简体中文](README.zh-CN.md) · 🇹🇼 [繁體中文](README.zh-TW.md) · 🇺🇸 [English](README.md) · 🇯🇵 [日本語](README.ja.md)

---

## 🎉 專案介紹

**mcp-flow** 是一款專為 AI Agent 工作流設計的 Python 原生編排引擎，完全相容 Model Context Protocol (MCP) 協定。它將複雜的多步驟 AI 任務用簡潔的 YAML 設定檔來描述，自動處理執行順序、併發控制、錯誤重試和狀態管理。

**一句話理解**：用 YAML 寫工作流，像寫劇本一樣編排 AI Agent。

### 核心能力

| 能力 | 說明 |
|------|------|
| 🔗 **MCP 原生** | 原生連接 MCP Server，自動發現工具和資源 |
| 📋 **YAML 驅動** | 聲明式工作流設定，無需編寫 Python 程式碼 |
| ⚡ **並行執行** | 自動分析依賴拓撲，最大化並行效率 |
| 🛡️ **容錯重試** | 可配置指數退避重試 + 逾時控制 |
| 🔍 **可觀測性** | 結構化日誌、完整執行報告 |
| 🌍 **多語言文檔** | 中英日繁四語覆蓋 |

---

## ✨ 核心特色

### 1. 6 種步驟類型

```yaml
steps:
  - id: mcp_call      # 呼叫 MCP Server 工具
  - id: transform     # 資料轉換 / Python 運算式
  - id: condition     # 條件分支
  - id: parallel      # 並行執行多個子步驟
  - id: loop          # 迴圈遍歷集合
  - id: subworkflow   # 巢狀子工作流
```

### 2. 依賴感知調度

```yaml
steps:
  - id: fetch_data      # 第一階段：無依賴
  - id: process         # 等待 fetch_data 完成
    depends_on: [fetch_data]
  - id: notify          # 等待 process 完成
    depends_on: [process]
```

### 3. 優雅的容錯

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

## 🚀 快速開始

### 安裝

```bash
# 從 PyPI 安裝
pip install mcp-flow

# 從原始碼安裝
pip install git+https://github.com/gitstq/mcp-flow.git

# 開發模式安裝
git clone https://github.com/gitstq/mcp-flow.git
cd mcp-flow
pip install -e ".[dev]"
```

> ⚠️ **中國大陸用戶**：推薦使用國內鏡像
> ```bash
> pip install mcp-flow -i https://pypi.tuna.tsinghua.edu.cn/simple
> ```

### 初始化專案

```bash
mcp-flow init my-workflow
cd my-workflow
```

### 編寫第一個工作流

```yaml
# workflow.yaml
name: hello-world
version: "1.0"
description: 我的第一個 mcp-flow 工作流

variables:
  greeting: "你好"
  target: "世界"

servers:
  - name: filesystem
    command: npx
    args: ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]

steps:
  - id: greet
    name: 生成問候語
    type: transform
    transform: "ctx['greeting'] + ', ' + ctx['target'] + '!'"
    output: message

  - id: save
    name: 儲存到檔案
    type: mcp_call
    server: filesystem
    tool: write_file
    arguments:
      path: "/tmp/hello_mcp_flow.txt"
      content: "{{message}}"
    depends_on: [greet]
```

### 執行

```bash
# 標準執行
mcp-flow run workflow.yaml

# 帶參數
mcp-flow run workflow.yaml --var greeting="Hello" --var target="World"

# 驗證模式（不執行）
mcp-flow run workflow.yaml --dry-run

# JSON 輸出
mcp-flow run workflow.yaml --output json
```

---

## 📖 詳細使用指南

### 工作流結構

```yaml
name: workflow-name          # 工作流名稱（必需）
version: "1.0"              # 版本號
description: "..."          # 描述

variables:                   # 全域變數
  key: value

retry:                       # 全域重試策略
  max_attempts: 3
  initial_delay: 1.0
  exponential_base: 2.0

timeout:                     # 全域逾時（秒）
  seconds: 30.0

servers:                     # MCP Server 定義
  - name: server-name
    command: ...
    args: [...]
    transport: stdio

steps:                        # 工作流步驟
  - id: step_id
    name: "步驟名稱"
    type: mcp_call|transform|condition|parallel|loop|subworkflow
```

### 步驟類型詳解

#### MCP Call（呼叫 MCP 工具）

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

#### Transform（資料轉換）

```yaml
- id: transform_step
  type: transform
  transform: "ctx['input'].upper()"
  output: transformed
```

#### Condition（條件分支）

```yaml
- id: check
  type: condition
  condition: "ctx['count'] > 10"
```

#### Parallel（並行執行）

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

#### Loop（迴圈遍歷）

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

### 運算式參考

| 運算式 | 說明 | 範例 |
|--------|------|------|
| `ctx['key']` | 取得變數值 | `ctx['name']` |
| `ctx['obj']['field']` | 巢狀存取 | `ctx['data']['id']` |
| `{{var}}` | 範本替換 | `{{base_url}}/api` |
| `"str".method()` | 字串方法 | `'hello'.upper()` |
| `a > b and c < d` | 邏輯運算 | `count > 0` |

---

## 💡 設計思路與迭代規劃

### 設計原則

1. **YAML First**：所有設定都用 YAML 宣告，不需要寫 Python 程式碼就能定義複雜工作流
2. **協定中立**：透過 MCP 協定連接各類 AI 服務，保持最大相容性
3. **輕量可嵌入**：零外部依賴（核心庫僅用 httpx/anyio/PyYAML），可嵌入任何 Python 應用
4. **安全優先**：運算式求值在受限的命名空間中執行，阻止危險操作

### 未來迭代路線圖

- [ ] **v1.1**：Webhook 觸發 + HTTP API 服務模式
- [ ] **v1.2**：可視化流程圖編輯器（Web UI）
- [ ] **v1.3**：內建常用 MCP Server 整合包
- [ ] **v2.0**：分散式執行（多節點並行調度）
- [ ] 插件系統：自訂步驟類型插件
- [ ] AI 輔助：自動生成工作流設定

---

## 📦 包裝與部署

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

## 🤝 貢獻指南

歡迎各種形式的貢獻！

- 🐛 回報 Bug → [GitHub Issues](https://github.com/gitstq/mcp-flow/issues)
- 💡 提出功能建議 → [GitHub Discussions](https://github.com/gitstq/mcp-flow/discussions)
- 📖 完善文檔 → 提交 PR
- 🔧 貢獻程式碼 → Fork + PR

詳見 [CONTRIBUTING.md](CONTRIBUTING.md)

---

## 📄 開源協定

本專案基於 [MIT License](LICENSE) 開源。
