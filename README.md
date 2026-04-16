# 🎯 mcp-flow

**Python-native MCP workflow orchestration engine** — build, run, and scale AI agent pipelines with YAML definitions and native MCP protocol support.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9+-green.svg)](https://www.python.org/)
[![Version](https://img.shields.io/badge/version-1.0.0-blue.svg)](https://pypi.org/project/mcp-flow/)

🇨🇳 [简体中文](README.zh-CN.md) · 🇹🇼 [繁體中文](README.zh-TW.md) · 🇺🇸 [English](README.md) · 🇯🇵 [日本語](README.ja.md)

---

## 🎉 项目介绍

**mcp-flow** 是一款专为 AI Agent 工作流设计的 Python 原生编排引擎，完全兼容 Model Context Protocol (MCP) 协议。它将复杂的多步骤 AI 任务用简洁的 YAML 配置文件来描述，自动处理执行顺序、并发控制、错误重试和状态管理。

**一句话理解**：用 YAML 写工作流，像写剧本一样编排 AI Agent。

### 核心能力

| 能力 | 说明 |
|------|------|
| 🔗 **MCP 原生** | 原生连接 MCP Server，自动发现工具和资源 |
| 📋 **YAML 驱动** | 声明式工作流配置，无需编写 Python 代码 |
| ⚡ **并行执行** | 自动分析依赖拓扑，最大化并行效率 |
| 🛡️ **容错重试** | 可配置指数退避重试 + 超时控制 |
| 🔍 **可观测性** | 结构化日志、完整执行报告 |
| 🌍 **多语言文档** | 中英日繁四语覆盖 |

---

## ✨ 核心特性

### 1. 6 种步骤类型

```yaml
steps:
  - id: mcp_call      # 调用 MCP Server 工具
  - id: transform     # 数据转换 / Python 表达式
  - id: condition     # 条件分支
  - id: parallel      # 并行执行多个子步骤
  - id: loop          # 循环遍历集合
  - id: subworkflow   # 嵌套子工作流
```

### 2. 依赖感知调度

```yaml
steps:
  - id: fetch_data      # 第一阶段：无依赖
  - id: process         # 等待 fetch_data 完成
    depends_on: [fetch_data]
  - id: notify          # 等待 process 完成
    depends_on: [process]
```

### 3. 优雅的容错

```yaml
retry:
  max_attempts: 3
  initial_delay: 1.0
  exponential_base: 2.0
  max_delay: 30.0

timeout:
  seconds: 60.0
```

### 4. MCP Server 即插即用

```yaml
servers:
  - name: filesystem
    command: npx
    args: ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]
    transport: stdio
  - name: github
    command: uvx
    args: ["mcp-server-github"]
    transport: stdio
```

---

## 🚀 快速开始

### 安装

```bash
# 从 PyPI 安装（推荐）
pip install mcp-flow

# 或从源码安装
pip install git+https://github.com/gitstq/mcp-flow.git

# 开发模式安装
git clone https://github.com/gitstq/mcp-flow.git
cd mcp-flow
pip install -e ".[dev]"
```

> ⚠️ **中国大陆用户**：推荐使用国内镜像
> ```bash
> pip install mcp-flow -i https://pypi.tuna.tsinghua.edu.cn/simple
> ```

### 初始化项目

```bash
mcp-flow init my-workflow
cd my-workflow
# 编辑 workflow.yaml 开始吧！
```

### 编写第一个工作流

```yaml
# workflow.yaml
name: hello-world
version: "1.0"
description: 我的第一个 mcp-flow 工作流

variables:
  greeting: "你好"
  target: "世界"

servers:
  - name: filesystem
    command: npx
    args: ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"]

steps:
  - id: greet
    name: 生成问候语
    type: transform
    transform: "ctx['greeting'] + ', ' + ctx['target'] + '!'"
    output: message

  - id: save
    name: 保存到文件
    type: mcp_call
    server: filesystem
    tool: write_file
    arguments:
      path: "/tmp/hello_mcp_flow.txt"
      content: "{{message}}"
    depends_on: [greet]

  - id: log
    name: 记录结果
    type: transform
    transform: "ctx['message']"
    output: final_output
    depends_on: [save]
```

### 运行工作流

```bash
# 标准运行
mcp-flow run workflow.yaml

# 带参数运行
mcp-flow run workflow.yaml --var greeting="Hello" --var target="World"

# 验证模式（不执行，只检查）
mcp-flow run workflow.yaml --dry-run

# JSON 输出
mcp-flow run workflow.yaml --output json

# 详细日志
mcp-flow run workflow.yaml --verbose
```

### 输出示例

```
✅ Workflow Result
┌────────────────────────────────────────┐
│ Workflow: hello-world                  │
│ Status:     success                    │
│ Duration:   245.67ms                  │
│ Steps:      3 executed                 │
└────────────────────────────────────────┘

Step Results
═════════════════════════════════════════
 ID    Name              Status   Duration
─────────────────────────────────────────
 greet 生成问候语         success     0.5ms
 save 保存到文件         success    12.3ms
 log  记录结果           success     0.2ms
```

---

## 📖 详细使用指南

### 工作流结构

```yaml
name: workflow-name          # 工作流名称（必需）
version: "1.0"               # 版本号
description: "..."           # 描述

variables:                   # 全局变量
  key: value

retry:                       # 全局重试策略
  max_attempts: 3
  initial_delay: 1.0
  exponential_base: 2.0

timeout:                     # 全局超时（秒）
  seconds: 30.0

servers:                     # MCP Server 定义
  - name: server-name
    command: ...
    args: [...]
    env: {}
    transport: stdio

steps:                        # 工作流步骤
  - id: step_id
    name: "步骤名称"
    type: mcp_call|transform|condition|parallel|loop|subworkflow
    # ... 类型相关字段
```

### 步骤类型详解

#### MCP Call（调用 MCP 工具）

```yaml
- id: call_mcp
  type: mcp_call
  server: filesystem         # 引用的 server 名称
  tool: write_file           # MCP 工具名
  arguments:                 # 工具参数（支持 {{}} 模板）
    path: "/tmp/out.txt"
    content: "{{message}}"
  output: mcp_result          # 保存返回结果
  depends_on: [previous_step] # 依赖前置步骤
  retry:
    max_attempts: 3
```

#### Transform（数据转换）

```yaml
- id: transform_step
  type: transform
  # 支持 Python 表达式，ctx 包含所有变量
  transform: "ctx['input'].upper()"
  output: transformed
```

#### Condition（条件分支）

```yaml
- id: check
  type: condition
  condition: "ctx['count'] > 10"
```

#### Parallel（并行执行）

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

#### Loop（循环遍历）

```yaml
- id: process_items
  type: loop
  loop_over: "items"           # 要遍历的集合
  loop_variable: "item"         # 循环变量名
  loop_max_iterations: 1000
  steps:
    - id: process_one
      type: transform
      transform: "ctx['item'] * 2"
```

### 表达式参考

| 表达式 | 说明 | 示例 |
|--------|------|------|
| `ctx['key']` | 获取变量值 | `ctx['name']` |
| `ctx['obj']['field']` | 嵌套访问 | `ctx['data']['id']` |
| `{{var}}` | 模板替换 | `{{base_url}}/api` |
| `"str".method()` | 字符串方法 | `'hello'.upper()` |
| `a > b and c < d` | 逻辑运算 | `count > 0` |

### CLI 命令参考

| 命令 | 说明 |
|------|------|
| `mcp-flow run <file>` | 运行工作流 |
| `mcp-flow validate <file>` | 验证 YAML 语法 |
| `mcp-flow init [dir]` | 初始化示例项目 |
| `mcp-flow info` | 显示版本和环境信息 |

### 选项

```
--input, -i      KEY=VALUE  输入变量
--dry-run               验证模式（不执行）
--verbose, -v           详细日志
--quiet, -q             静默模式
--output, -o             输出格式：json|yaml|table
--max-parallel          最大并发数
--var                   设置变量
```

---

## 💡 设计思路与迭代规划

### 设计原则

1. **YAML First**：所有配置都用 YAML 声明，不需要写 Python 代码就能定义复杂工作流
2. **协议中立**：通过 MCP 协议连接各类 AI 服务，保持最大兼容性
3. **轻量可嵌入**：零外部依赖（核心库仅用 httpx/anyio/PyYAML），可嵌入任何 Python 应用
4. **安全优先**：表达式求值在受限的命名空间中执行，阻止危险操作

### 架构设计

```
┌─────────────────────────────────────────────────┐
│                   User (YAML)                   │
└──────────────────┬──────────────────────────────┘
                   │
┌──────────────────▼──────────────────────────────┐
│         Workflow Loader (YAML → Objects)        │
└──────────────────┬──────────────────────────────┘
                   │
┌──────────────────▼──────────────────────────────┐
│       Workflow Engine (Dependency Graph)         │
│  ┌─────────────┐  ┌──────────────┐  ┌────────┐ │
│  │ Scheduler   │  │ Step Executor │  │ Retry  │ │
│  └─────────────┘  └──────────────┘  └────────┘ │
└──────────────────┬──────────────────────────────┘
                   │
┌──────────────────▼──────────────────────────────┐
│           MCP Client (Protocol Layer)           │
│  ┌──────────┐ ┌──────────┐ ┌─────────────────┐ │
│  │ stdio    │ │ SSE       │ │ streamable-http │ │
│  └──────────┘ └──────────┘ └─────────────────┘ │
└──────────────────┬──────────────────────────────┘
                   │
┌──────────────────▼──────────────────────────────┐
│              MCP Servers (External)              │
│  filesystem / github / fetch / slack / ...       │
└─────────────────────────────────────────────────┘
```

### 未来迭代路线图

- [ ] **v1.1**：Webhook 触发 + HTTP API 服务模式
- [ ] **v1.2**：可视化流程图编辑器（Web UI）
- [ ] **v1.3**：内置常用 MCP Server 集成包
- [ ] **v2.0**：分布式执行（多节点并行调度）
- [ ] **插件系统**：自定义步骤类型插件
- [ ] **AI 辅助**：自动生成工作流配置（自然语言 → YAML）

---

## 📦 打包与部署

### Python 包发布

```bash
# 构建 wheel
pip install build
python -m build

# 发布到 PyPI
pip install twine
python -m twine upload dist/*
```

### Docker 部署

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install -e .
ENTRYPOINT ["mcp-flow"]
CMD ["--help"]
```

```bash
docker build -t mcp-flow:latest .
docker run --rm mcp-flow:latest run workflow.yaml
```

### CI/CD 集成

```yaml
# GitHub Actions 示例
- name: Run mcp-flow workflow
  run: |
    pip install mcp-flow
    mcp-flow run workflow.yaml --var ENV=production
```

---

## 🤝 贡献指南

欢迎各种形式的贡献！

- 🐛 报告 Bug → [GitHub Issues](https://github.com/gitstq/mcp-flow/issues)
- 💡 提出功能建议 → [GitHub Discussions](https://github.com/gitstq/mcp-flow/discussions)
- 📖 完善文档 → 提交 PR
- 🔧 贡献代码 → Fork + PR

详见 [CONTRIBUTING.md](CONTRIBUTING.md)

---

## 📄 开源协议

本项目基于 [MIT License](LICENSE) 开源。

---

⭐ **如果这个项目对你有帮助，请给它一个 Star！**
