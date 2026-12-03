# AI Research Workbench

**本地优先、证据可回跳的论文研究工作台。**

A local-first research workbench for evidence-grounded paper reading, citation tracing and multi-paper analysis.

[![CI](https://github.com/awawuming/AI-Research-Workbench/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/awawuming/AI-Research-Workbench/actions/workflows/checks.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)](backend/requirements.txt)
[![Node 24](https://img.shields.io/badge/node-24-339933?logo=node.js&logoColor=white)](frontend/package.json)

<p align="center">
  <img src="docs/assets/workbench.png" alt="AI Research Workbench 文献列表" width="100%">
</p>
<p align="center"><sub>界面截图使用演示数据，不含个人文献库。</sub></p>

<details>
<summary>移动端布局</summary>
<p align="center">
  <img src="docs/assets/workbench-mobile.png" alt="AI Research Workbench 移动端文献列表" width="320">
</p>
</details>

## 为什么做这个

读论文最耗时的往往不是“读完”，而是读完之后的问题：

- 这条结论来自哪一页、哪一段？模型回答有没有原文依据？
- 正文里的引用编号到底指向哪篇？那篇原文是怎么说的？
- 三篇论文的方法差异，能不能并排看，而不是来回切窗口？
- 元数据是自动抓的还是我手改的？哪个来源更可信？

AI Research Workbench 把这些问题的答案放回同一个界面，并以**证据溯源**为第一原则：

- 每个元数据字段带来源与置信度，人工修正即锁定，外部数据不再覆盖。
- 每条分析保存可回跳的原文片段，回答与证据双向定位。
- 引用编号只做“指向候选”的校验，不假装证明论断成立。
- 默认本地运行，PDF、数据库、笔记和分析记录都留在本机。

## 功能

| 模块 | 能力 |
| --- | --- |
| **文献库** | 拖拽/文件夹批量导入 PDF，DOI/arXiv 标识符导入；sha256 + 标识符双去重；多版本保留；主题、标签、阅读状态、星标、软删除/恢复 |
| **元数据** | PDF 启发式 → arXiv / Crossref / OpenAlex 降级链；来源 + 置信度全程记录；低置信命中进“影子建议”待裁决；人工修正锁定 |
| **阅读** | PyMuPDF 解析章节与分块；PDF / 问答 / 卡片并排；原生选字浮动工具栏；拖拽平移；全文查找；证据高亮 |
| **检索与问答** | 向量 + 关键词混合检索（pgvector + tsvector + RRF）；流式问答；引用编号校验；无证据时明确拒答 |
| **阅读卡片** | 按“问题 / 方法 / 目标与损失 / 形状与公式 / 实验证据 / 局限 / 待查问题 / 复述”分字段；个人笔记与 AI 草稿分开；字段绑定证据与复习日期 |
| **引用追踪** | 点击正文编号或常见作者年份引用，匹配库内参考文献；在旁栏打开目标 PDF 并定位候选段落；返回时恢复页码、缩放和滚动位置 |
| **多论文工作区** | 同页文档标签、固定对照论文、独立视口；2–6 篇论文对照已保存的笔记；导出带论文链接的 Markdown |
| **分析记录** | 发送前预览来源片段；流式输出可停止；历史与缓存；结果和原文双向定位；API Key 仅存后端 |
| **任务与导出** | 后台任务进度/失败原因/重试；元数据 CSV / JSON 导出；数据库与 PDF 备份脚本 |

远程分析默认关闭。不配置任何远程 Key 时，导入、阅读、卡片、笔记、本地 embedding 检索仍然可用。

## 快速开始

### 环境要求

| 依赖 | 版本 | 说明 |
| --- | --- | --- |
| Windows | 10/11 | 主要验证环境；`scripts\*.bat` 面向 Windows |
| Docker Desktop | 启用 WSL2 后端 | 运行 PostgreSQL 17 + pgvector（端口 5433） |
| Python | 3.13 | 后端；可用 `uv` 加速建环境 |
| Node.js | 24+ | 前端（Vite 8 / React 19） |
| Ollama | 可选 | 本地 embedding 与问答；不装也能阅读和管理文献 |

Linux / macOS 没有一键脚本，按下面的手动步骤操作即可；CI 在 Ubuntu 上跑同一套后端与前端测试。

### Windows 一键启动

双击 [`scripts\start.bat`](scripts/start.bat)：

1. 检查并启动 Docker 引擎；
2. 拉起 PostgreSQL 并等待健康检查；
3. 首次运行时创建后端 venv、安装前后端依赖；
4. 执行数据库迁移；
5. 在独立窗口启动后端与前端，健康检查通过后自动打开浏览器。

```text
前端  http://127.0.0.1:5174
后端  http://127.0.0.1:8601       API 文档 /docs
数据库 127.0.0.1:5433
```

停止服务用 [`scripts\stop.bat`](scripts/stop.bat)（PostgreSQL 容器保留，数据不受影响）。

### 手动启动（跨平台）

```bash
# 1. 数据库
docker compose up -d

# 2. 后端
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # PowerShell: Copy-Item .env.example .env
python -m alembic upgrade head
PYTHONPATH=. python -m uvicorn app.main:app --host 127.0.0.1 --port 8601

# 3. 前端（新终端）
cd frontend
npm ci
npm run dev
```

打开 <http://127.0.0.1:5174>。后端启动后可以先访问 <http://127.0.0.1:8601/api/v1/health>，确认 `db: true`。

## 配置

### 元数据联系邮箱

编辑 `backend/.env`，把 `ARW_METADATA_MAILTO` 改成真实邮箱。Crossref / OpenAlex 的 polite pool 会给更稳定的限流待遇。该文件不入库，模板见 [`backend/.env.example`](backend/.env.example)。

### 本地模型（Ollama）

默认配置在 [`backend/config/providers.yaml`](backend/config/providers.yaml)：

- chat：`qwen3:8b`
- embedding：`bge-m3`

```bash
ollama pull qwen3:8b
ollama pull bge-m3
```

建议在系统环境变量设置 `OLLAMA_CONTEXT_LENGTH=16384`（Ollama 默认 4096，会静默截断长文）。换 embedding 模型后，需要在论文详情里重建索引。

### 远程分析 API（可选）

在“模型设置”里配置 DeepSeek、OpenCode Console / Go 或任意 OpenAI 兼容接口。支持 Chat Completions / Responses、流式与非流式、自定义超时和代理。

- 默认关闭，保存后需要主动点“连接测试”。
- Key 保存在后端数据目录的 `data/private/analysis.json`，不返回浏览器、不存 localStorage、不进入导出。
- 远程分析只发送界面中预览过的原文片段；是否计费由供应商规则决定。
- OpenCode Go 主要面向编码代理，用于论文分析前请先核对套餐适用范围。

## 工作流

```text
导入 PDF / DOI / arXiv
  → 自动补元数据（人工修正即锁定）
  → 解析章节与分块、建立混合索引
  → 阅读 / 选字 / 提问 / 写阅读卡片
  → 点击引用编号追踪参考文献
  → 选 2–6 篇做对照，导出 Markdown
```

## 架构

```mermaid
flowchart LR
  UI["React 19 + Ant Design 6<br/>Vite 8"] -->|"/api/v1"| API["FastAPI<br/>Python 3.13"]
  API --> SVC["Domain services<br/>documents · metadata · workspace · jobs"]
  SVC --> DB[("PostgreSQL 17<br/>pgvector")]
  SVC --> BLOB[("data/blobs<br/>PDF · sha256")]
  SVC --> META["Crossref / OpenAlex / arXiv"]
  SVC --> LLM["Ollama / OpenAI-compatible API"]
```

后端模块边界由 `import-linter` 强制：

- `documents` 不依赖 AI / 任务 / 组织模块；
- `metadata` 只依赖 `domain` / `adapters`；
- `workspace` / `export` 不依赖其他业务模块；
- `adapters` 不知道任何业务模块；
- `domain` 不依赖 `adapters` / `modules` / `api`。

详见 [`docs/RESEARCH-WORKBENCH-ARCHITECTURE.md`](docs/RESEARCH-WORKBENCH-ARCHITECTURE.md) 和 [`backend/pyproject.toml`](backend/pyproject.toml)。

## 项目结构

```text
backend/
  app/
    core/        配置、数据库
    domain/      ORM 模型、标识符规则
    adapters/    blob 存储、PyMuPDF、元数据 providers、模型适配
    modules/     documents | metadata | parsing | retrieval | citations
                 reading_cards | research | workspace | jobs | export
    api/        路由（编排点，可引用任何 service）
  alembic/       数据库迁移
  tests/         集成测试
  unit_tests/    单元测试
frontend/
  src/           React 页面、面板、PDF 阅读器、状态测试
  e2e/           浏览器验收辅助
docs/            产品规格、架构、数据模型、验收与工作流
scripts/         启动、停止、测试、备份、浏览器验收
data/            运行时数据（不入库）
```

## 测试与 CI

```bash
# 后端（需要独立测试库，详见 scripts/run-tests.bat）
cd backend
python -m pytest tests unit_tests -q
lint-imports

# 前端
cd frontend
npm test
npm run lint
npm run build
```

[`.github/workflows/checks.yml`](.github/workflows/checks.yml) 在 push / pull request 时运行：

- 后端：pytest + `lint-imports`，使用 pgvector 服务容器和独立测试库；
- 前端：`npm ci`、构建、Vitest、oxlint；
- 浏览器验收：合成论文 + mock API + Playwright，不调用付费服务，也不需要真实 Key。

本地可复现浏览器验收：

```bash
pip install -r backend/requirements-dev.txt -r backend/requirements-acceptance.txt
cd frontend && npm ci && npx playwright install --with-deps chromium && npm run build && cd ..
python scripts/browser_acceptance.py
```

截图与日志写入忽略提交的 `.artifacts/browser`。

## 数据与隐私

- 默认本地运行，没有遥测。
- `data/`、`backend/.env`、`data/private/` 不进入 Git。
- 原始 PDF 按 sha256 命名，只读不可变；数据库 + `data/blobs/` 构成备份集。
- 远程分析只发送界面预览过的原文片段；Key 只存后端，不返回浏览器、不进入导出。
- 备份：`scripts\backup.bat`；恢复演练：`scripts\restore-drill.bat`。现有备份脚本不保证包含 `data/private/analysis.json`。

## 已知限制

- 扫描版 PDF / 无文本层需要 OCR，本版不承诺全覆盖。
- 引用编号校验只验证“指向已提供的来源”，不证明论断被充分支持。
- 论文对比最多 6 篇；审阅使用有上限的跨章节片段，不等同于逐字审核全文。
- 复杂双栏参考文献、跨行断句、歧义作者年份仍可能需要人工确认。
- 前端初始 bundle 仍偏大（约 1.1 MB），后续做代码分割。
- 一键脚本以 Windows 为主；Linux / macOS 使用手动步骤或 CI 脚本。

## 路线图

- [ ] 前端代码分割与首屏瘦身
- [ ] 示例数据 / 演示模式，降低首次运行门槛
- [ ] OCR 与扫描 PDF 支持
- [ ] 引用证据强度评分（区分“指向”与“支持”）
- [ ] 更完整的暗色模式与无障碍细节

## 文档

- [产品规格](docs/RESEARCH-WORKBENCH-PRODUCT-SPEC.md)
- [技术调研与选型](docs/RESEARCH-WORKBENCH-TECH-RESEARCH.md)
- [架构设计与风险登记](docs/RESEARCH-WORKBENCH-ARCHITECTURE.md)
- [数据模型](docs/RESEARCH-WORKBENCH-DATA-MODEL.md)
- [0.3 更新与验收清单](docs/RELEASE-ACCEPTANCE.md)
- [阅读卡片工作流](docs/READING-CARDS.md)
- [引用追踪工作流](docs/CITATION-WORKFLOW.md)
- [CV / 自监督知识库与 skills 工作流](docs/KNOWLEDGE-BASE-CV-SSL.md)

## 许可

[MIT](LICENSE)。

依赖许可提示：PyMuPDF 采用 AGPL-3.0 或商业双许可；如果你分发本项目的二进制或把它作为网络服务提供，请自行确认 AGPL 合规，或购买商业许可。其余依赖（FastAPI、SQLAlchemy、PostgreSQL/pgvector、React、Ant Design、pdf.js、Ollama 等）遵循各自许可证。

## 致谢

- [FastAPI](https://fastapi.tiangolo.com/)、[SQLAlchemy](https://www.sqlalchemy.org/)、[PostgreSQL](https://www.postgresql.org/) / [pgvector](https://github.com/pgvector/pgvector)
- [React](https://react.dev/)、[Ant Design](https://ant.design/)、[Vite](https://vite.dev/)、[pdf.js](https://mozilla.github.io/pdf.js/)
- [PyMuPDF](https://pymupdf.readthedocs.io/)、[Ollama](https://ollama.com/)
- [Crossref](https://www.crossref.org/)、[OpenAlex](https://openalex.org/)、[arXiv](https://arxiv.org/)
