# clarify-nl · 明言

**把含糊的自然语言，转成更准确、更专业的表述与结构化规格。**

> Turn fuzzy natural language into precise, machine-readable specs — with first-class support for Chinese vague terms.

[![test](https://github.com/AstraeusChen/clarify-nl/actions/workflows/test.yml/badge.svg)](https://github.com/AstraeusChen/clarify-nl/actions/workflows/test.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen)]()

---

## 它解决什么问题

你写给人看的话，和机器能直接执行的话，中间隔着一层损耗。

```text
你说：  帮我搞个登录功能，要安全点，尽快
AI 猜： 什么算安全？尽快是今天还是下周？做完了什么样算完成？
```

每次都要靠 AI 猜，结果就飘。**猜错一次，返工三小时。**

`clarify-nl` 做三件事：

1. **拆**——把这句话拆成动作、对象、约束、期限、交付物
2. **问**——把说不清的地方变成具体问题，而且每个问题带可衡量的参考量纲
3. **组**——输出一份结构化规格 + 一段专业表述 + 一条给 AI 的提示词

拆完再看：

```text
目标：实现登录功能。

待确认：
1. [时效]   『尽快』的截止时间是哪天几点？      参考：如 11 月 30 日 18:00 前
2. [安全性] 『安全』指防注入、传输加密还是权限控制？ 参考：参数化查询 / 全站 HTTPS / 最小权限
3. [验收]   做到什么程度算完成？                参考：主流程可跑通 + 3 类异常有提示

已做的假设（若不成立请纠正）：
- 交付物未指定，默认交付：可直接运行的产物 + 简明使用说明
- 沿用项目现有技术栈与代码风格
```

**清晰度评分** 会告诉你这句话现在有多能被执行：上面这句 **63/100**。
把问题补上之后：

```text
明天18点前完成登录接口，必须使用JWT，不能修改数据库表结构，
交付物为接口代码与文档，验收标准是三个登录场景全部通过
                                        ↓
                                   97/100
```

---

## 30 秒上手

```bash
git clone https://github.com/<your-name>/clarify-nl.git
cd clarify-nl
pip install -e .
```

```bash
clarify "帮我搞个登录功能，要安全点，尽快"
```

零第三方依赖，纯标准库。Python 3.10+ 即可。

---

## 三种用法

### 1. 命令行

```bash
# 终端彩色摘要（默认）
clarify "这个再优化一下"

# 输出结构化 JSON，便于二次处理
clarify "优化登录接口性能" --format json

# 只取给 AI 的提示词，直接粘到对话框
clarify "写个周报" --only prompt

# 从文件读，写到文件
clarify -f 需求.txt --format md -o 规格.md

# 管道
echo "把首页做得好看点" | clarify

# 批量：一份需求文档里多条需求，一次全处理
clarify -f examples/requirements-sample.md --batch

# 检查模式：发现模糊表达就返回退出码 1，可以直接挂到 CI 上
git log -1 --pretty=%B | clarify --check

# 候选词发现：从语料里找出词典还没收录的可疑模糊词
clarify -f 需求文档.md --suggest-terms
```

### 2. Python 库

```python
from clarify_nl import clarify

spec = clarify("帮我搞个登录功能，要安全点")
print(spec.clarity_score)        # 63
print(spec.obj)                  # 登录功能
print(spec.refined)              # 专业表述
print(spec.prompt)               # 给 AI 的提示词
print(spec.open_questions[0])    # {'kind': 'vague', 'term': '安全', ...}

# 语言默认自动判断；也可强制
clarify("make the homepage nicer", lang="en")
```



### 3. MCP Server（给 AI 客户端用）

```bash
python -m clarify_nl.mcp_server
```

在 Claude Code / Cursor 的 `mcpServers` 里加：

```json
{
  "mcpServers": {
    "clarify-nl": {
      "command": "python",
      "args": ["-m", "clarify_nl.mcp_server"]
    }
  }
}
```

暴露两个工具：

| 工具 | 用途 |
|---|---|
| `clarify` | 返回完整规格报告（含待确认清单） |
| `clarify_prompt` | 只返回结构化提示词，可直接作为下一步任务的输入 |

这样 AI 遇到「优化一下」「做得好看点」时，可以先调用它把要求问清楚，而不是硬猜。

---

## 它怎么工作

```text
输入
 │
 ├─ 1. 归一化  去口水词、统一全半角、切句        （只做无损清理）
 │
 ├─ 2. 要素抽取 动作 / 对象 / 约束 / 期限 / 交付物  （抽不到就留空，不猜）
 │
 ├─ 3. 歧义检测 模糊词 / 比较级无基准 / 指代不明 / 缺验收 / 缺期限
 │             每个问题都绑定一个「可衡量维度」和「参考量纲」
 │
 └─ 4. 组装    spec.json（机器读）
              refined.md（人读，可直接复制给别人）
              prompt.md （AI 读，含执行规则）
```

### 关键设计：否定语境不算任务

```text
"明天 18 点前完成登录接口，不能修改数据库表结构"
                  ↑ 这才是任务        ↑ 这是约束，不是任务
```

动作词出现在「不能 / 不要 / 禁止」之后时会被跳过，避免把约束误判成目标。

### 关键设计：问题必须带量纲

不清不楚的追问等于没问。

| 坏问题 | 本项目的问题 |
|---|---|
| 「请说得更具体」 | 「『尽快』的截止时间是哪天几点？参考：11 月 30 日 18:00 前」 |
| 「性能要求是什么」 | 「『流畅』的帧率或响应目标是多少？参考：60 FPS / 无超过 200ms 的卡顿」 |

### 关键设计：重复的问题不重复问

已经问了「『这个』指什么」，就不会再问「对象是什么」；
已经问了「『尽快』是几点」，就不会再补一条「交付期限是什么时候」。

---

## 为什么不是又一个「大模型套壳」

**默认不调用任何模型。** 所有判断都来自可读、可改、可测试的规则。

| | 纯 LLM | 纯规则 | 本项目 |
|---|---|---|---|
| 离线可用 | ✗ | ✓ | ✓ |
| 无需 API key | ✗ | ✓ | ✓ |
| 每条判断可解释 | ✗ | ✓ | ✓ |
| 结果稳定可复现 | ✗ | ✓ | ✓ |
| 复杂句改写质量 | 强 | 弱 | 规则 + 可选 LLM |

需要更强改写时再开：

```bash
export CLARIFY_LLM_API_KEY=sk-...
export CLARIFY_LLM_BASE_URL=https://api.deepseek.com/v1   # 任意 OpenAI 兼容服务
export CLARIFY_LLM_MODEL=deepseek-chat

clarify "帮我搞个登录功能" --llm
```

模型只负责改写措辞和补充问题，**不会改动规则已确定的结构化字段**——你说过的话不会被模型改掉。

---

## 词典才是这个项目的核心

`src/clarify_nl/lexicon.py` 里是全部判断依据：

```python
VAGUE_TERMS = {
    "尽快": ("时效", "『尽快』的截止时间是哪天几点？", "如 11 月 30 日 18:00 前"),
    "安全": ("安全性", "『安全』指防注入、传输加密、还是权限控制？",
             "如 参数化查询 / 全站 HTTPS / 最小权限"),
    ...
}
```

加一个词，就多一种被识别的模糊表达：

```python
"能用就行": ("质量", "『能用』的合格线是什么？", "如 主流程可跑通，不要求异常处理"),
```

**不知道补什么？让工具从语料里找：**

```bash
clarify -f 你的需求文档.md --suggest-terms
```

它会扫出「要 X 一点」「比较 X」「X 些」这类句式里、词典还没收录的词，
带上出现次数和上下文，你只需要判断哪些值得收录：

```text
发现 3 个候选词（词典未收录，按出现次数排序）：

1. 扁平  ×2
   上下文：…图标要扁平些，整体风格要扁平些…
2. 圆润  ×1
   上下文：…边框要圆润点…
```

目前收录：模糊词 83 条、动作动词 106 条、领域关键词 110 个（5 类）、时间正则 15 条。

**欢迎 PR 补充你所在行业的模糊词。** 这是最容易贡献、也最有价值的部分。

---

## 局限（写清楚，免得你踩坑）

- **不做句法分析**。对象抽取是"动作词之后到标点"的启发式，复杂长句会抽错边
- **指代消解只做检测，不做消解**。它能告诉你「这个」有问题，但不能替你还原成什么
- **领域只有 5 类粗分类**。它不判断业务对不对，只管说得清不清楚
- **评分只反映要素齐全度**，不是内容质量分。一句话要素齐全但方向错了，照样 97 分
- **英文支持是次要的**。词典以中文为主，英文只覆盖常用动词和形容词

这些不是"以后会做"的空话，是明确的边界。用它的时候心里有数。

---

## 开发

```bash
pip install -e ".[dev]"
pytest
```

```text
src/clarify_nl/
├── lexicon.py      词典（核心资产）
├── normalize.py    归一化
├── extract.py      要素抽取
├── detect.py       歧义检测
├── assemble.py     组装 spec / refined / prompt
├── render.py       JSON / YAML / Markdown 渲染
├── cli.py          命令行
├── discover.py     候选模糊词发现
├── llm.py          可选 LLM 增强
└── mcp_server.py   MCP 适配层（stdio，零依赖）
```

88 项测试覆盖归一化、抽取、检测、渲染、CLI、批量/检查模式和 MCP 协议，
在 Python 3.10~3.13 上跑 CI。

---

## License

MIT
