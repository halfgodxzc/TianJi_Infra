# TianJi Infra（天机 · 贵阳捉鸡麻将引擎与多 LLM 对战基础设施）

[![CI](https://github.com/halfgodxzc/TianJi_Infra/actions/workflows/ci.yml/badge.svg)](https://github.com/halfgodxzc/TianJi_Infra/actions/workflows/ci.yml)
[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-blue.svg)](LICENSE)
[![C++17](https://img.shields.io/badge/C%2B%2B-17-00599C.svg)](#快速开始)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](#快速开始)

[English](README.en.md) | [引擎精确规则书](docs/guiyang_rules.md) | [更新日志](CHANGELOG.md) | [贡献指南](CONTRIBUTING.md)

**TianJi Infra** 是一套面向 **AI Agent / 大模型评测 / 强化学习环境研究** 的纯基础设施开源项目，包含：

1. **高性能 C++17 贵阳捉鸡麻将核心引擎（`libgy` + `pybind11`）**：完整实现四人零和贵阳捉鸡麻将规则（固定鸡 / 翻鸡 / 金鸡 / 冲锋鸡 / 责任鸡 / 闷豆·转弯豆·点豆 / 无豆平胡禁点炮 / 报听 / 荒庄查叫与五维分类账本），附带 **23 套 C++ 单元测试**。
2. **面向大模型的 Headless JSON 协议（`gymj.headless`）**：零历史拼接、每步约 `2.3 KB` 的严格部分可观测（Partial-Observation）自包含 JSON 快照 + 引擎自动生成的 ~700 Token 精确规则书 + 即时风险标签（`CHONGFENG_CANDIDATE`、`CAPTURE_RESPONSIBILITY_CHICKEN`、`WIN_HAND`、`DECLARE_READY_LOCK`）。
3. **零第三方依赖的多 LLM 复式换座竞技场（`gymj.headless arena`）**：纯 Python 标准库接入任意 OpenAI 兼容 API（DeepSeek / OpenAI / OpenRouter / Gemini / Qwen / Ollama / vLLM），支持**同牌墙 4 次复式换座（消除发牌运气方差）**、多桌并发、非法输出自动重试与安全兜底、Token / 延迟统计、Markdown/JSON 战报与完整逐帧回放。

> 本仓库仅开源引擎与评测基础设施（**零 PyTorch 依赖、不包含模型训练管线或私有权重**），并通过 `ArenaPlayer` 抽象接口支持你自由接入任何 LLM、规则策略或自定义模型。

---

## 为什么用贵阳捉鸡麻将做 LLM 推理基准？

相比传统棋类或静态问答，四人贵阳捉鸡麻将天然具备四个极难伪造的评测维度：

- **非完全信息 + 多人零和博弈**：只能看到本人手牌与公开牌河/副露，必须推断三家听口与风险。
- **高密度多步组合推理**：每一手都需要权衡向听数、有效进张、牌型结构与副露时机。
- **非对称风险定价（捉鸡体系）**：鸡分约占总分流 68%——早打幺鸡/八筒可搏冲锋鸡翻倍，但一旦被碰/杠就会触发责任鸡倒赔；终局无叫不仅烧鸡，荒庄还要被查叫赔分。
- **可复现的复式换座对照**：同一副牌墙轮转四个座位打 4 局，把“牌运”对消掉，直接测出模型真实的推理与风险决策能力。

---

## 实测亮点：多 LLM 同牌墙复式基准

在完全相同的牌墙种子（`2026121511..2026121514` × 4 次换座，`assist=basic`）下，我们使用本基础设施组织了 **2v2 复式对抗**（每队控制对家两席），对比了不同推理配置的大模型与一个 80 万参数专用小模型基线（以及大模型间 2v2）：

### 1. 同牌墙开/关思维链 vs 轻量模型（对阵 80 万参数专用小模型基线）

| LLM 对手配置（零微调，仅接入本协议） | 前 8 局净分（同牌墙） | 前 8 局场均/sr | 16 局净分 | 16 局场均/sr | 叫牌率（16 局 / 8 局） | 胡牌率（16 局 / 8 局） | 均耗时/步 | 非法重试 / 兜底 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`DeepSeek-V4.1-Flash`（开 thinking `low`）** | **`-2`** | **`-0.13`** | — | — | `68.8%`（8 局） | `25.0%`（8 局） | `16.4 s` | `18 / 0`（191 步） |
| **`Gemini-3.5-Flash-Lite`（轻量快推）** | **`-248`** | `-15.50` | **`-501`** | `-15.66` | `6.3%` / `6.3%` | `0.0%` / `0.0%` | — | `0 / 0`（449 步） |
| **`DeepSeek-V4.1-Flash`（关 thinking）** | **`-343`** | `-21.44` | **`-703`** | `-21.97` | `25.0%` / `31.3%` | `3.1%` / `6.3%` | `0.52 s` | `0 / 0`（401 步） |

### 2. 前沿 Agent 间 2v2 对抗（4 局，`assist=basic`）

- **Antigravity vs `DeepSeek-V4.1-Flash`（1214，thinking `low`）**：**`+41 : -41`**（3 胜 1 负，叫牌率 `87.5%` vs `62.5%`）。

### 三个核心发现
1. **协议可用性极高**：零微调大模型仅靠 ~700 Token 规则书与每步 ~2.3 KB JSON 快照，**1,041 次累计决策中实现 0 次协议崩溃（0 fallback）**。
2. **教科书级的“思维链（CoT）价值”分化**：同一模型（`DeepSeek-V4.1-Flash`）在完全同一批前 8 局牌墙上，开 thinking `low` 时与专用小模型战成 **`-2 : +2`**（势均力敌）；关掉 thinking 后，401 步 JSON 依然 100% 合法，但叫牌率从 `68.8%` 断崖跌到 `25.0%`，净分崩至 **`-343`（8 局）/ `-703`（16 局）**。
3. **推理成本与专用智能的鲜明对照**：大模型需要每步消耗数千个思考 Token、耗时十余秒，才能在复杂组合博弈中追平几十毫秒级别的专用策略。

---

## 系统架构

```mermaid
flowchart LR
    subgraph CPP["C++17 Core Engine (libgy)"]
        A[Arena & Rules<br/>贵阳捉鸡规则 / 零和账本]
        B[Algo<br/>向听 / 进张 / 和牌判定]
        C[Encoders<br/>部分可观测状态 & 动作编码]
    end

    subgraph PY["Python Infra (python/gymj)"]
        D[_gymj pybind11 Extension]
        E[GymjEnv / ShantenTeacher]
        F[gymj.headless<br/>Snapshot / Rules / Stateless CLI]
        G[gymj.headless.arena<br/>4-Way Duplicate Tournament]
    end

    subgraph PLAYERS["Pluggable Players"]
        H[OpenAI-Compat LLMs<br/>DeepSeek / OpenAI / Ollama / vLLM]
        I[CLI / Coding Agents<br/>stdin-stdout JSONL / new-act]
        J[Custom ArenaPlayer<br/>Rule / Search / Neural Bot]
    end

    CPP --> D --> E --> F --> G
    G <--> H
    F <--> I
    G <--> J
```

---

## 快速开始

### 1. 环境要求
- C++17 编译器（GCC 9+ / Clang 10+ / MSVC 2022）
- CMake 3.20+
- Python 3.10+ 与 `pybind11`（仅编译 C++ 扩展需要；运行时无任何第三方依赖）

### 2. 编译 C++ 引擎、Python 扩展并运行全量单测

**Linux / macOS：**
```bash
pip install -r requirements.txt
PYBIND11_DIR=$(python -m pybind11 --cmakedir)
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DGYMJ_BUILD_PYTHON=ON -Dpybind11_DIR="$PYBIND11_DIR"
cmake --build build -j
ctest --test-dir build --output-on-failure

# 运行 Python Headless & Arena 单元测试
PYTHONPATH=python python -m unittest discover -s tests -p "test_headless*.py" -v
```

**Windows (MSVC Build Tools / PowerShell)：**
```powershell
pip install -r requirements.txt
$pb = (python -m pybind11 --cmakedir)
cmake -S . -B build -G "NMake Makefiles" -DCMAKE_BUILD_TYPE=Release -DGYMJ_BUILD_PYTHON=ON "-Dpybind11_DIR=$pb"
cmake --build build
ctest --test-dir build --output-on-failure

$env:PYTHONPATH = "$PWD\python"
python -m unittest discover -s tests -p "test_headless*.py" -v
```

---

## Headless 协议与 CLI 用法

### 1. 导出引擎精确规则书（作为 LLM System Prompt）
```bash
PYTHONPATH=python python -m gymj.headless rules --tile-format zh --assist basic
```

### 2. 无状态单步模式（适合 Agent 工具调用，状态文件 < 1 KB）
```bash
# 开一局（对战 3 个 ShantenTeacher）
PYTHONPATH=python python -m gymj.headless new --state-file round.json --seed 20261215 --assist basic

# 读取输出 JSON 中的 legal_actions，提交 choice（例如 0）
PYTHONPATH=python python -m gymj.headless act --state-file round.json --choice 0
```

### 3. 交互式 JSONL 流模式（适合管道/子进程集成）
```bash
PYTHONPATH=python python -m gymj.headless play --seed 20261215 --assist basic --emit-rules
# 向 stdin 逐行发送 {"choice": 0} 或直接发送整数 0，stdout 逐行输出下一帧快照或 round_end 结算
```

### 4. 一键运行多 LLM 复式换座赛（`arena`）
编辑 [examples/llm_arena_roster.example.json](examples/llm_arena_roster.example.json)，配置你的 API Key 环境变量（**切勿把 Key 写进文件**）：

```bash
export DEEPSEEK_API_KEY="sk-..."   # Windows PowerShell: $env:DEEPSEEK_API_KEY="sk-..."

# 4 副牌墙 × 4 次换座 = 16 局，4 桌并发，自动输出 leaderboard.md / leaderboard.json / replays.jsonl
PYTHONPATH=python python -m gymj.headless arena \
  --roster examples/llm_arena_roster.example.json \
  --walls 4 \
  --seed-start 2026121511 \
  --assist basic \
  --workers 4 \
  --output-dir results/demo_arena
```

### 5. 接入你自己的 Bot（`ArenaPlayer` 插件接口）
```python
from gymj.headless.arena import ArenaPlayer, PlayerDecision, TeacherPlayer, run_duplicate_match

class MyCustomBot(ArenaPlayer):
    def __init__(self, name: str):
        self.name = name

    def decide(self, snapshot: dict, *, rules_prompt: str, session) -> PlayerDecision:
        # snapshot 包含完整的自包含牌桌状态与 legal_actions
        return PlayerDecision(choice=0, reason="my_policy")

players = [MyCustomBot("MyBot-A"), TeacherPlayer(name="Teacher-A"),
           MyCustomBot("MyBot-B"), TeacherPlayer(name="Teacher-B")]
report = run_duplicate_match(players, seeds=[2026121511, 2026121512], rotate_seats=True)
```

---

## 目录结构

```text
TianJi_Infra/
├── CMakeLists.txt                   # C++17 引擎、23 套单测与 pybind11 构建配置
├── libgy/                           # C++17 核心引擎、向听/进张算法、状态编码与 pybind11 绑定
├── python/gymj/
│   ├── env.py / teacher.py / ...    # Python 环境封装、冲锋鸡追踪与规则基线 ShantenTeacher
│   └── headless/                    # Headless JSON 协议、规则书生成、无状态 CLI 与多 LLM Arena
├── examples/                        # 多 LLM 复式赛配置示例
├── tests/                           # 23 套 C++ 单元测试 + 12 项 Python Headless/Arena 测试
├── benchmarks/                      # C++ 进张算法基准测试
└── docs/                            # 中英文贵阳捉鸡麻将引擎精确规则书
```

---

## 许可证

本项目采用 **[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)**（`SPDX-License-Identifier: LicenseRef-MITNC-1.0`）：除 Anthropic 及其关联实体/爬虫/模型外，任何个人、研究者、团队与企业均可按 MIT 同等权限自由使用、修改、分发与商用。
