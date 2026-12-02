# AI Research Workbench

面向个人研究者的、以证据溯源为第一原则的本地论文研究工作台。

- 规划文档：[`docs/`](docs/)（Phase 0 五份报告 + 最终审计报告）
- 当前版本：**0.3 · 双 AI 与多论文研究工作区**（保留 science 风格；Docling 为可选解析器）
- 更新步骤与整体验收清单：[`docs/RELEASE-ACCEPTANCE.md`](docs/RELEASE-ACCEPTANCE.md)
- 阅读卡片、升级与验证说明：[`docs/READING-CARDS.md`](docs/READING-CARDS.md)
- 第一阶段引用追踪与双论文阅读：[`docs/CITATION-WORKFLOW.md`](docs/CITATION-WORKFLOW.md)
- 2026-12-02 CV/自监督初始知识库与 skills 工作流：[`docs/KNOWLEDGE-BASE-CV-SSL.md`](docs/KNOWLEDGE-BASE-CV-SSL.md)

## 技术栈

| 层 | 选型 |
| --- | --- |
| 后端 | Python 3.13 + FastAPI + SQLAlchemy 2.0 + Alembic + Pydantic v2 |
| 数据库 | PostgreSQL 17 + pgvector（Docker，端口 5433） |
| 解析 | PyMuPDF（P1 用于首页探测；P2 扩展为完整解析管线） |
| 元数据 | Crossref / OpenAlex / arXiv API（polite pool，来源+置信度全程可溯源） |
| 任务 | DB 队列（ProcessingJob）+ 进程内 worker |
| 前端 | React 19 + TypeScript + Vite + Ant Design 5 |

架构原则见 `docs/RESEARCH-WORKBENCH-ARCHITECTURE.md`；模块边界由 import-linter 强制（`backend/pyproject.toml`）。

## 日常使用（推荐）

本项目现在由工作区根目录 `launcher/` 中央启动器统一编排（Hub 地址 http://127.0.0.1:8787）：ARW 前端固定 5174，与 AI-DevFlow 的前端默认端口错开，避免 127.0.0.1 端口冲突导致路由错位；也可继续双击本项目的 `scripts\start.bat` 单独启动。

端口一览：ARW 前端 5174 / 后端 8601 / PG 5433。

**双击 `scripts\start.bat` 一键启动**——脚本会依次：检查/启动 Docker 引擎 → 拉起 PostgreSQL → （首次）自动装依赖 → 清理僵尸端口 → 执行数据库迁移 → 在独立窗口启动后端与前端 → 健康检查通过后自动打开浏览器。

- **一键停止**：`scripts\stop.bat`（PostgreSQL 容器保持运行，数据不受影响）
- **备份**：`scripts\backup.bat`（建议每周）；恢复演练：`scripts\restore-drill.bat`
- **测试**：`scripts\run-tests.bat`
- 服务窗口直接关闭 = 停止对应服务；再点一次 start.bat 会自动清端口重启

## 已知环境注意事项

1. **Docker Desktop 稳定性**：2026-11-07 曾出现 WSL 后端反复崩溃（数分钟内引擎消失）。已做两层缓解：`%USERPROFILE%\.wslconfig` 限制 WSL 内存 3GB（防与 Ollama 大模型争内存）；compose 配置 `restart: unless-stopped`。若再次遇到"应用全挂"，顺序为：开 Docker Desktop → 等引擎 → 双击 start.bat。
2. **修改 Docker Desktop 设置（如代理）后**，必须让它完成"重启 WSL"，否则引擎会持续不稳、镜像拉取失败。手动等价操作：`wsl --shutdown` 后重开 Docker Desktop。
3. **Ollama 模型**：切换问答模型后首次提问含冷加载（60~113s）。不用时建议卸载大模型释放内存：`curl http://localhost:11434/api/generate -d "{\"model\":\"模型名\",\"keep_alive\":0}"`。

## 手动启动（调试用）

```bash
# 1. 数据库（首次会拉取镜像；国内网络建议配置 Docker 镜像加速）
docker compose up -d

# 2. 后端（首次：cd backend && uv venv --python 3.13 .venv
#    && uv pip install -r requirements-dev.txt --python .venv）
scripts\start-backend.bat        # http://127.0.0.1:8601  (API 文档 /docs)

# 3. 前端
scripts\start-frontend.bat       # http://localhost:5174
```

配置在 `backend/.env`（`ARW_` 前缀环境变量可覆盖）：**把 `ARW_METADATA_MAILTO` 改成真实邮箱**（Crossref/OpenAlex polite pool 会给更稳定的限流待遇）。

## 测试与边界检查

```bash
scripts\run-tests.bat
```

- 测试连独立库 `arw_test` / `arw_migrate`（首次运行自动创建），不碰开发库
- 合成 PDF 工厂覆盖：单栏/双栏/中文/损坏/无文本层，无网络依赖（外部 API 全部 mock）
- import-linter 强制 5 条模块边界合约

## 数据与备份

- `data/blobs/`：原始 PDF（sha256 命名，**只读不可变**）；`data/exports/`：导出
- 数据库 `arw` + `data/blobs/` 目录 = 完整备份集（P2 将提供备份恢复演练脚本）

## 已实现功能

- 导入：拖拽/文件夹批量上传、DOI/arXiv 标识符导入；sha256+标识符双去重；损坏文件拒绝并给出原因
- 文件版本：同一论文多版本（v1 预印本/v2 终稿），旧版保留
- 元数据：自动提取（PDF 启发式 → arXiv/Crossref/OpenAlex 降级链）+ 人工修正（修正即锁定，外部永不覆盖）+ 低置信命中进"影子建议"待裁决
- 组织：研究主题（Topic）、标签、阅读状态、星标、软删除/恢复
- 任务：进度/失败原因透明可查、可重试
- 导出：元数据 CSV / JSON
- 阅读：PyMuPDF 解析、章节与分块、混合检索、流式问答、引用编号校验与原文高亮
- 学习：PDF / 问答 / 卡片并排；个人笔记与 AI 草稿分开保存；按字段绑定证据与复习日期
- 对比：当前列表选择 2–10 篇论文，对比已保存的个人笔记，导出带论文链接的 Markdown
- 引用追踪：点击正文编号引用，匹配库内参考文献，在旁栏阅读 PDF、检索及定位相关段落候选；返回时恢复主论文页码、缩放和滚动位置
- 双 AI：本地 embedding 建索引和检索；远程 OpenAI 兼容接口负责解释、审阅、提问和多论文对比，支持 Chat Completions / Responses
- 多论文工作区：同页文档标签、固定对照论文、独立视口、参考文献追踪；常见作者年份引用可识别，歧义保留人工确认
- 研究操作：原生选字浮动工具栏、独立拖拽模式、全文查找、证据夹、笔记修改与 Markdown 导出
- 分析记录：发送前预览来源片段，流式输出可停止，保存历史与缓存，结果和原文双向定位；API Key 仅存后端

分析 API 默认关闭，可在“模型设置”配置 DeepSeek、OpenCode Console / Go 或自定义兼容接口。Go 套餐主要面向编码代理，论文分析请先核对适用性。可选 Docling 依赖单独安装 `backend/requirements-docling.txt`。

升级后先运行数据库迁移（现有启动脚本会自动执行）；旧 embedding 索引需在论文详情点击“重建索引”。
引用编号有效只表示指向候选片段，内容支持程度仍需阅读原文确认。

## 模块结构

```
backend/app/
  core/       配置、数据库
  domain/     ORM 模型、标识符规则
  adapters/   存储(blob) / PyMuPDF / 元数据 providers
  modules/    documents | metadata | workspace | jobs | export（纯服务，互不依赖）
  api/        路由（编排点，可引用任何 service）
frontend/src/ App.tsx（列表+导入+任务）| PaperDrawer.tsx（详情+元数据修正）
```
