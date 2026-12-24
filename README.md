# TianJi Infra（贵阳捉鸡麻将引擎与 Headless 对战环境）

[![CI](https://github.com/halfgodxzc/TianJi_Infra/actions/workflows/ci.yml/badge.svg)](https://github.com/halfgodxzc/TianJi_Infra/actions/workflows/ci.yml)
[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-blue.svg)](LICENSE)
[![C++17](https://img.shields.io/badge/C%2B%2B-17-00599C.svg)](#快速开始)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](#快速开始)

[English](README.en.md) | [规则说明](docs/guiyang_rules.md) | [更新日志](CHANGELOG.md) | [贡献指南](CONTRIBUTING.md)

**TianJi Infra** 是一个四人贵阳捉鸡麻将的规则引擎与命令行对战环境，可用于强化学习环境搭建、Agent 接入与大模型对局测试。仓库包含三部分内容：

1. **C++17 规则引擎（`libgy` + `pybind11`）**：实现四人零和贵阳捉鸡麻将规则（固定鸡、翻鸡、金鸡、冲锋鸡、责任鸡、闷豆/转弯豆/点豆、无豆平胡禁点炮、报听、荒庄查叫及分项账本），包含 23 套 C++ 单元测试。
2. **Headless JSON 协议（`gymj.headless`）**：每个决策步输出一帧约 `2.3 KB` 的自包含公开牌桌 JSON（不含他家暗牌），配套由引擎规则生成的文本说明（约 700 Token）以及即时动作提示（冲锋鸡风险、责任鸡捕获、报听锁定、胡牌等），支持无状态单步读写与 `stdin/stdout` 流式交互。
3. **多模型复式对局工具（`gymj.headless arena`）**：仅使用 Python 标准库调用 OpenAI 兼容接口（如 DeepSeek、OpenAI、OpenRouter、Gemini、Qwen、Ollama、vLLM），支持同牌墙四次换座、多桌并发、非法输出重试与默认兜底、延迟与 Token 统计，以及对局回放导出。

> 说明：本仓库只包含引擎、协议与对局评测工具，不依赖 PyTorch，也不包含模型训练代码或权重文件。如需接入自定义策略或神经网络模型，可通过 `ArenaPlayer` 接口扩展。

---

## 为什么选择贵阳捉鸡麻将？

目前开源社区主流的麻将 AI 环境（如 `mjx`、`Mortal/Libriichi`）大多围绕日本立直麻将构建。日麻规则成熟，且拥有数百万局高段位人类牌谱可供监督学习预训练；在单局结算上，得分也主要集中在胡牌与放铳事件上。

本项目选择四人贵阳捉鸡麻将（108 张纯数牌），主要因为它能提供几个日麻环境较少覆盖的研究问题：

- **没有公开高手牌谱**：缺少大规模人类专家数据打底，适合测试算法从零自博弈或从简单规则出发的探索能力，尤其是开杠、番型转换等低频决策。
- **结算噪声大，单步归因难**：贵阳麻将中近七成的分数流动来自“鸡分”而非胡牌本身。终局随机翻出的鸡牌会同时对四家的手牌、副露和牌河计分，且受“有叫收鸡、无叫烧鸡”的条件限制。单步决策 1～2 分的真实优劣，很容易被单局二十多分的结算波动掩盖，常规强化学习算法在这里更容易遇到信噪比瓶颈。
- **攻防与保听紧耦合**：牌池去掉了全部字牌缓冲，没有振听规则，且“无豆平胡只能自摸”。为了避险盲目拆牌会导致终局失叫并承受烧鸡与查叫罚分，模型需要在进张效率、留鸡风险与防点炮之间持续做权衡。
- **便于做回放对照与降噪实验**：引擎底层采用确定性种子与极小前缀状态回放，支持同牌墙四次换座（减少评测时的发牌运气干扰），也方便回退到任意中间决策点做分支续打（Replay）与归因分析。

---

## 小样本复式对局测试

为验证协议的可用性，我们在相同牌墙种子（`2026121511..2026121514` × 4 次换座，`assist=basic`）下跑了一组 2v2 复式测试（每方控制对家两席），对比了未经微调的通用大模型与一个 80 万参数的内部专用小模型基线：

| 对手配置（仅通过本协议接入） | 前 8 局净分（同牌墙） | 前 8 局每席均分 | 16 局净分 | 16 局每席均分 | 叫牌率（16 局 / 8 局） | 胡牌率（16 局 / 8 局） | 平均耗时/步 | 重试 / 兜底 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `DeepSeek-V4.1-Flash`（`reasoning_effort=low`） | `-2` | `-0.13` | — | — | `68.8%`（8 局） | `25.0%`（8 局） | `16.4 s` | `18 / 0`（191 步） |
| `Gemini-3.5-Flash-Lite` | `-248` | `-15.50` | `-501` | `-15.66` | `6.3%` / `6.3%` | `0.0%` / `0.0%` | — | `0 / 0`（449 步） |
| `DeepSeek-V4.1-Flash`（`thinking=disabled`） | `-343` | `-21.44` | `-703` | `-21.97` | `25.0%` / `31.3%` | `3.1%` / `6.3%` | `0.52 s` | `0 / 0`（401 步） |

另有一组 4 局 2v2 Agent 对局（Antigravity 对阵 `DeepSeek-V4.1-Flash`，`reasoning_effort=low`，`assist=basic`），比分为 `+41 : -41`（叫牌率 `87.5%` 对 `62.5%`）。

这组测试局数不多，不作为严格的牌力排名，但能看到两点比较清楚的现象：
1. **协议稳定性**：仅依赖规则提示词与单步 JSON 快照，上述累计 1,041 次模型决策均未触发默认兜底（`0 fallback`）。
2. **思考预算的影响**：在同一批前 8 局牌墙上，`DeepSeek-V4.1-Flash` 开启思考时与小模型基线分差接近（`-2`），关闭思考后虽然 401 步输出格式全部合法，但叫牌率从 `68.8%` 降到 `31.3%`（16 局为 `25.0%`），说明多步手牌组合与风险权衡对显式推理较为敏感。

---

## 结构概览

```mermaid
flowchart LR
    subgraph CPP["C++17 Engine (libgy)"]
        A[Arena & Rules<br/>贵阳捉鸡规则 / 零和账本]
        B[Algo<br/>向听 / 进张 / 和牌判定]
        C[Encoders<br/>公开观测 & 动作编码]
    end

    subgraph PY["Python Layer (python/gymj)"]
        D[_gymj pybind11 扩展]
        E[GymjEnv / ShantenTeacher]
        F[gymj.headless<br/>快照 / 规则文本 / 无状态 CLI]
        G[gymj.headless.arena<br/>四次换座复式赛]
    end

    subgraph PLAYERS["接入方式"]
        H[OpenAI 兼容接口<br/>DeepSeek / OpenAI / Ollama / vLLM]
        I[命令行 Agent<br/>stdin-stdout JSONL / new-act]
        J[自定义 ArenaPlayer<br/>规则 / 搜索 / 神经网络策略]
    end

    CPP --> D --> E --> F --> G
    G <--> H
    F <--> I
    G <--> J
```

---

## 快速开始

### 方式一：直接安装预编译包（无需 C++ 编译器）
```bash
pip install tianji-mahjong
# 或使用 uv 直接运行
uvx tianji-mahjong rules --tile-format zh --assist basic
```

安装为 Agent Skill（支持 `SKILL.md` 规范的 AI 工具）：
```bash
npx skills add halfgodxzc/TianJi_Infra
```

### 方式二：从源码编译（含全量 C++ 单元测试）

#### 1. 环境要求
- C++17 编译器（GCC 9+ / Clang 10+ / MSVC 2022）
- CMake 3.20+
- Python 3.10+ 与 `pybind11`（仅编译 C++ 扩展时使用，运行期无额外第三方依赖）

#### 2. 编译与测试

**Linux / macOS：**
```bash
pip install -r requirements.txt
PYBIND11_DIR=$(python -m pybind11 --cmakedir)
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DGYMJ_BUILD_PYTHON=ON -Dpybind11_DIR="$PYBIND11_DIR"
cmake --build build -j
ctest --test-dir build --output-on-failure
```

**Windows (MSVC Build Tools / PowerShell)：**
```powershell
pip install -r requirements.txt
$pb = (python -m pybind11 --cmakedir)
cmake -S . -B build -G "NMake Makefiles" -DCMAKE_BUILD_TYPE=Release -DGYMJ_BUILD_PYTHON=ON "-Dpybind11_DIR=$pb"
cmake --build build
ctest --test-dir build --output-on-failure
```

---

## 命令行用法

### 1. 输出规则提示词（可用作 System Prompt）
```bash
PYTHONPATH=python python -m gymj.headless rules --tile-format zh --assist basic
```

### 2. 无状态单步模式（适合外部工具按步调用，状态文件小于 1 KB）
```bash
# 新建一局（其余三家默认使用规则基线 ShantenTeacher）
PYTHONPATH=python python -m gymj.headless new --state-file round.json --seed 20261215 --assist basic

# 根据输出 JSON 中的 legal_actions 提交对应 choice
PYTHONPATH=python python -m gymj.headless act --state-file round.json --choice 0
```

### 3. 交互式 JSONL 流模式（适合子进程管道通信）
```bash
PYTHONPATH=python python -m gymj.headless play --seed 20261215 --assist basic --emit-rules
# 向 stdin 按行写入 {"choice": 0} 或整数 0，stdout 按行返回下一帧快照或终局结算
```

### 4. 运行多模型复式换座对局（`arena`）
参考 [examples/llm_arena_roster.example.json](examples/llm_arena_roster.example.json) 配置参赛席位，并通过环境变量传入 API Key（不要将密钥写入配置文件）：

```bash
export DEEPSEEK_API_KEY="sk-..."   # Windows PowerShell: $env:DEEPSEEK_API_KEY="sk-..."

# 4 副牌墙 × 4 次换座 = 16 局，4 桌并发，输出 leaderboard.md / leaderboard.json / replays.jsonl
PYTHONPATH=python python -m gymj.headless arena \
  --roster examples/llm_arena_roster.example.json \
  --walls 4 \
  --seed-start 2026121511 \
  --assist basic \
  --workers 4 \
  --output-dir results/demo_arena
```

### 5. 接入自定义策略（`ArenaPlayer` 接口）
```python
from gymj.headless.arena import ArenaPlayer, PlayerDecision, TeacherPlayer, run_duplicate_match

class MyCustomBot(ArenaPlayer):
    def __init__(self, name: str):
        self.name = name

    def decide(self, snapshot: dict, *, rules_prompt: str, session) -> PlayerDecision:
        return PlayerDecision(choice=0, reason="my_policy")

players = [MyCustomBot("MyBot-A"), TeacherPlayer(name="Teacher-A"),
           MyCustomBot("MyBot-B"), TeacherPlayer(name="Teacher-B")]
report = run_duplicate_match(players, seeds=[2026121511, 2026121512], rotate_seats=True)
```

---

## 目录结构

```text
TianJi_Infra/
├── CMakeLists.txt                   # C++17 引擎、测试与 pybind11 构建配置
├── libgy/                           # C++17 规则引擎、向听/进张计算、状态编码与 Python 绑定
├── python/gymj/
│   ├── env.py / teacher.py / ...    # Python 环境封装、冲锋鸡状态追踪与规则基线 ShantenTeacher
│   └── headless/                    # JSON 快照协议、规则提示词生成、CLI 与复式对局工具
├── examples/                        # 对局名单配置示例
├── tests/                           # 23 套 C++ 单元测试与 12 项 Python Headless/Arena 测试
├── benchmarks/                      # C++ 进张计算耗时基准
└── docs/                            # 中英文贵阳捉鸡麻将规则说明（与引擎实现一致）
```

---

## 许可证

本项目采用 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)（`SPDX-License-Identifier: LicenseRef-MITNC-1.0`）。除许可证列明的排除主体（Anthropic 及其关联方、爬虫与模型）外，其他个人、研究者与机构均可按 MIT 同等条款使用、修改、分发和商用。
