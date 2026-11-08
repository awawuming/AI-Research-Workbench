# AI Research Workbench — Phase 0 最终审计报告

- 日期：2026-11-07
- 阶段：Phase 0（项目立项审计、需求分析与总体架构规划）收尾
- 结论：**PASS — 可以进入 Phase 1**（进入前需完成 §8 的用户确认清单；理由见 §9）

---

## 1. 本阶段完成情况

| 工作包 | 内容 | 交付位置 | 状态 |
| --- | --- | --- | --- |
| WP1 产品需求分析 | 6 大功能域 40+ 功能点逐项分析（问题/输入/输出/依赖/版本决策/理由） | PRODUCT-SPEC §4 | ✅ |
| WP2 用户核心工作流 | 5 条工作流（操作/系统/AI/数据/失败环节/人工确认）+ 3 条硬性产品规则 | PRODUCT-SPEC §5 | ✅ |
| WP3 技术方案调研 | PDF 解析/元数据/RAG/模型接入/前后端，全部对照官方来源核实 | TECH-RESEARCH §1–§5 | ✅ |
| WP4 系统架构设计 | 总体图/模块职责/依赖规则/数据流/双时序图/扩展接口 | ARCHITECTURE §2–§9 | ✅ |
| WP5 数据模型 | 16+ 实体（含 2 个必要新增）、三轴版本化、证据锚点、删除策略 | DATA-MODEL 全文 | ✅ |
| WP6 风险与技术难点 | 15 项风险（原因/影响/等级/预防/失败处理/验收方法） | ARCHITECTURE §11（R1–R15），ROADMAP 各阶段引用 | ✅ |
| WP7 版本规划 | Phase 1–6（目标/边界/任务/测试/验收/风险/完成条件）+ 阶段门 | ROADMAP 全文 | ✅ |
| WP8 开源复用调查 | 10+ 项目核实（许可证/活跃度/集成建议）+ 前端组件 | TECH-RESEARCH §6 | ✅ |

## 2. 交付文档路径

全部位于 `D:\练手练习\项目\AI-Research-Workbench\docs\`：

1. [RESEARCH-WORKBENCH-PRODUCT-SPEC.md](RESEARCH-WORKBENCH-PRODUCT-SPEC.md) — 产品规格与工作流
2. [RESEARCH-WORKBENCH-TECH-RESEARCH.md](RESEARCH-WORKBENCH-TECH-RESEARCH.md) — 技术调研与选型
3. [RESEARCH-WORKBENCH-ARCHITECTURE.md](RESEARCH-WORKBENCH-ARCHITECTURE.md) — 架构设计与风险登记
4. [RESEARCH-WORKBENCH-DATA-MODEL.md](RESEARCH-WORKBENCH-DATA-MODEL.md) — 数据模型
5. [RESEARCH-WORKBENCH-ROADMAP.md](RESEARCH-WORKBENCH-ROADMAP.md) — 分阶段路线图
6. 本文件 — PHASE0-FINAL-REPORT.md

## 3. 最终推荐架构（摘要）

**模块化单体**：FastAPI 单进程 + PostgreSQL(pgvector) 容器 + 文件系统 blob；前端 React+TS。

```
前端(React/AntD/react-pdf) → REST /api/v1 + SSE
  → 服务层（10 模块：Document/Metadata/Parsing/Workspace/Analysis/
            Retrieval/Comparison/Notes/Export/JobRunner —— 唯一扩展点）
    → 适配层（Model Adapter｜Parser Adapters｜Metadata Providers）
      → PostgreSQL+pgvector（结构化数据+向量） / data/（blob 只读+derived）
      → 外部（Ollama/云 API/学术元数据/可选 Docker sidecar）——全部可换
```

三条贯穿性机制：**证据溯源**（EvidenceReference=位置+引文双锚定，quote 再锚定抗解析升级）、**三轴版本化**（文件/解析/分析互不覆盖，人工修改永远优先）、**配置化模型接入**（provider profile：本地 Ollama ↔ 云端 API ↔ 未来 Gateway 一键切换，即"预留 API 接口"要求的落地）。

## 4. 推荐技术栈（摘要，详见 TECH-RESEARCH §7）

| 领域 | 选择 |
| --- | --- |
| 解析 | PyMuPDF 2.x（锚点底座）+ Docling/MinerU（结构层，Phase 2 实测定主）+ GROBID（可选 sidecar） |
| 检索 | PostgreSQL + pgvector 0.8.x + rjieba→tsvector + RRF 混合；bge-m3 embedding；bge-reranker-v2-m3（可选） |
| 模型 | 自研薄适配层（OpenAI 兼容 + providers.yaml + Pydantic 校验重试）；本地 qwen3:8b/4b，云端 DeepSeek 主力、Qwen 备选 |
| 后端 | FastAPI + SQLAlchemy 2.0 + Alembic + Pydantic v2；DB 队列+进程池（无 Celery/Redis） |
| 前端 | React + TS + Vite + AntD + TanStack Table + react-pdf + react-markdown |
| Python | venv 锁 3.13（3.14 待依赖演练通过后可选） |

## 5. 第一版本范围（MVP = Phase 1 + Phase 2）

**In**：导入/去重/文件版本/元数据（自动+人工）/Topic/标签/状态 ｜ 解析+章节（含人工修正）+分块索引 ｜ PDF 阅读器+证据跳页高亮 ｜ 带证据问答（无证据不回答）｜ 最小导出 ｜ 任务进度与失败透明。

**Out**：结构化字段提取、比较、综述、假设管理（P3–P5）；公式处理、图表结构化（延后/受限标注）；一切 Agent 能力（P6+）；多用户/云同步/爬虫（非目标）。

MVP 成功标准见 PRODUCT-SPEC §6（4 条可验收判据）。

## 6. 暂缓实现的功能（明确延后清单）

| 功能 | 去向 | 理由 |
| --- | --- | --- |
| 数学公式还原 | P6+，不承诺 | 成本/收益最差；先诚实标注损失 |
| 图表提取与结构化 | P3（提取）/延后（结构化重建） | 启发式脆弱 |
| 层级文件夹分类 | 否决（Topic+标签替代） | 一论文多主题是常态 |
| 自动"论文排名" | 否决 | 学术结论必须用户下 |
| 实验计划模块 | 延后（笔记模板替代） | 不值得专门模块 |
| 引用图可视化 | P6+ | 好看非刚需 |
| OCR（扫描件） | 延后 | 需另行调研，不阻塞主线 |
| 自动标签建议 | P5 可选 | 错误标签比无标签更糟 |
| LangGraph/Pydantic AI/MCP Server | P6，需求驱动 | 当前薄适配层足够 |
| GROBID / translation-server sidecar | P2+ 可选 | 关键路径不依赖大容器 |

## 7. 主要技术风险（Top 5，全表见 ARCHITECTURE §11）

1. **R2 双栏阅读顺序错误**（🔴）：结构层解析器必须先在自建金标准集实测（P2 首任务，含中文样本）。
2. **R5 页码定位漂移**（🔴）：位置+quote 双锚定+再锚定任务兜底；stale 必显警示。
3. **R7/R8 AI 幻觉与跨论文混淆**（🔴）：无证据不回答、字段级提取、比较逐格取数禁拼全文。
4. **R9 长上下文与 8GB 显存约束**（🟡）：本地现实上限 ~16K ctx；章节 map-reduce；云端任务分工。
5. **R12/R15 索引一致性与备份**（🟡）：chunk 与向量同表同事务；P2 起每阶段恢复演练。

## 8. 尚未解决的问题（⚠️待确认项，均不阻塞架构）

| # | 待确认项 | 处理时机 |
| --- | --- | --- |
| 1 | Docling vs MinerU 双栏/中文实测表现；Marker 对照是否必要 | P2 任务 T2.1 |
| 2 | DeepSeek 当前模型命名（deepseek-chat 是否仍路由）与 V4.1 上下文 | P3 接入时以控制台为准（模型名已设计为配置项） |
| 3 | Python 3.14 全链 wheel 可用性 | P1 任务 T1.1（默认回退 3.13，低风险） |
| 4 | MinerU 自定义许可证附加条件原文；react-pdf 跨页高亮实现成本 | P2 前 |
| 5 | Zotero 本地 API 写支持版本；translation-server CNKI translator 成功率 | 集成评估时（均为可选项） |
| 6 | 8GB 卡实测 tokens/s 与 KV cache 上限（当前为估算） | P2 实测 |
| 7 | OpenAlex polite pool 新政细节（credits 制与 mailto 口径出入） | P1 接入时以响应头实测 |

## 9. 最终自检结果（对应任务书第八节 8 项检查）

1. **五份文档相互一致** ✅ — 功能编号（A/B/C/D/E/F）、风险编号（R1–R15）、实体名、阶段划分跨文档统一；审计中发现并修正 3 处不一致（F7 导出阶段归属、模块依赖图方向、架构图冗余节点）。
2. **技术方案有真实依据** ✅ — 关键事实（版本/许可证/限流/能力）均于 2026-11-07 经官方仓库/文档核实并附链接；无法核实者全部标 ⚠️待确认 并映射到验证任务，未当作事实使用。
3. **无重复模块** ✅ — 元数据服务与解析管线职责分离清晰（前者消费首页文本与外部 API，不重复建解析管线）；导出服务与笔记 Markdown 镜像用途不同。
4. **无过度设计** ✅ — 未引入微服务/Celery/独立向量库/LangChain；超出任务书实体清单的仅 2 个必要拆分（PaperAnalysisField 支撑字段级确认与证据、ResearchNoteRevision 支撑笔记修订），均有明确消费方。
5. **第一版本范围合理** ✅ — MVP=P1+P2 聚焦"可靠管理+有据问答"，含产品差异化核心（证据定位），无 AI 重功能前置。
6. **验收标准可执行** ✅ — 各阶段均有数值化判据与抽查协议（金标准集、30 次问答抽查、恢复演练），可独立判定通过与否。
7. **证据溯源贯穿** ✅ — 数据模型（§4.10/§6）→ 架构（§8）→ 产品规则（无证据不回答/无确认不比较/无引用不成文）→ 验收门（R5/R7/R8 判据）形成闭环。
8. **扩展建立在明确接口上** ✅ — 服务层=唯一扩展点（MCP/Agent 未来封装层）；AI API Gateway=provider profile 换 base_url；均为接口约定，未提前实现。

**结论：PASS。** 规划无重大缺陷；全部待确认项均为阶段内验证任务，且都有预审过的备选方案，不构成架构级不确定性。

进入 Phase 1 的前置条件（见 ROADMAP §"前置行动清单"）：用户审阅批准本报告、确认 v1 范围与目录位置、准备金标准论文集素材、（可选）确认云端 API key。

## 10. 停止声明

按任务书要求，本阶段到此为止：**不创建任何业务代码、不初始化前后端工程、不执行数据库迁移、不安装依赖、不启动 Phase 1**。等待用户审阅与批准。
