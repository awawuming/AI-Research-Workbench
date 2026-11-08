# AI Research Workbench — 系统架构设计

- 阶段：Phase 0（系统架构设计，WP4 + 风险评估 WP6）
- 版本：v0.1（待用户审阅）
- 日期：2026-11-07
- 关联文档：`RESEARCH-WORKBENCH-PRODUCT-SPEC.md`、`RESEARCH-WORKBENCH-TECH-RESEARCH.md`、`RESEARCH-WORKBENCH-DATA-MODEL.md`

## 1. 架构目标与约束

| 目标 | 落地手段 |
| --- | --- |
| 单人本地可用、稳定 | 模块化单体（一个后端进程 + PostgreSQL 容器），无微服务/消息中间件 |
| 证据优先 | EvidenceReference 为溯源中枢；解析产物版本化；原文 blob 不可变 |
| AI 能力可换、可扩展 | 模型适配层收口所有模型调用，provider 配置化（预留 Ollama/云 API/未来 Gateway 接口） |
| 未来可接 MCP / Agent / AIRI | 服务层为唯一扩展点，接口先约定、后实现（§9） |
| 维护成本可控 | 技术栈延续既有经验；依赖最小化；import 约束自动化 |

**明确不做**：Kubernetes、多租户/RBAC、Celery/Redis、独立向量数据库、LangChain（Phase 1–5）、任何提前抽象的 Agent 框架。

## 2. 总体架构图

```mermaid
flowchart TB
    subgraph Client["前端（React + TS + Vite + AntD）"]
        UI1[文献库/导入]
        UI2[PDF 阅读器<br/>react-pdf 证据高亮]
        UI3[问答/分析/比较矩阵]
        UI4[笔记/导出]
    end

    subgraph Backend["后端（FastAPI，模块化单体）"]
        API[REST API 层 /api/v1 + SSE 进度]
        subgraph Services["服务层（唯一扩展点）"]
            S1[Document Management]
            S2[Metadata Service]
            S3[PDF Processing]
            S4[Research Workspace]
            S5[Paper Analysis]
            S6[Retrieval Service]
            S7[Comparison Engine]
            S8[Research Notes]
            S9[Export Service]
            JOBS[Job Runner<br/>ProcessingJob 队列+进程池]
        end
        subgraph Adapters["适配层"]
            MA[Model Adapter<br/>OpenAI 兼容薄适配]
            PA[Parser Adapters<br/>PyMuPDF / Docling / MinerU / GROBID]
            ME[Metadata Providers<br/>Crossref / OpenAlex / arXiv / S2]
        end
    end

    subgraph External["外部（全部可选/可换）"]
        OLLAMA[Ollama 本地]
        CLOUD[DeepSeek / DashScope 云 API]
        GW[未来 AI API Gateway]
        META[学术元数据 API]
        SIDE[Docker sidecar<br/>GROBID / translation-server 可选]
    end

    DB[(PostgreSQL + pgvector<br/>结构化数据/向量/任务)]
    FS[(文件系统 data/<br/>blobs 只读 / derived / exports)]

    UI1 & UI2 & UI3 & UI4 --> API
    API --> Services
    S2 --> ME
    S5 & S6 & S7 & S8 --> MA
    S3 --> PA
    JOBS --> S3 & S5 & S6 & S7
    Services --> DB
    Services --> FS
    MA -.-> OLLAMA & CLOUD & GW
    ME -.-> META
    PA -.-> SIDE
```

## 3. 模块职责（10 模块）

| 模块 | 职责 | 输入 → 输出 | 边界/禁止事项 |
| --- | --- | --- | --- |
| 1. Document Management | 导入（拖拽/批量/DOI·arXiv 链接）、去重、文件版本、软删除/恢复 | 文件 → Paper/PaperFile/DocumentVersion | **禁止**依赖任何 AI/解析模块；只管文件与记录 |
| 2. Metadata Service | DOI/arXiv 识别、外部 API 查询、来源+置信度、人工确认合并 | 首页文本 → PaperMetadata | 外部命中永不覆盖 locked/用户字段；失败不阻塞导入 |
| 3. PDF Processing | 解析管线编排（PyMuPDF 底座 → Docling/MinerU 结构层 → GROBID 可选）、章节、分块 | PaperFile → ParsedDocument(+Section/Chunk) | **只写 derived 数据，绝不修改原始文件**；解析版本化，不覆盖旧版 |
| 4. Research Workspace | Workspace/Topic/Paper 组织、状态、标签、检索过滤 | 用户操作 → 组织关系变更 | 纯组织逻辑，不含 AI |
| 5. Paper Analysis | 字段级结构化提取（stated/inferred/not_found）、字段确认、分析版本管理 | ParsedDocument + 用户指令 → PaperAnalysis(+Field)+Evidence | 只消费解析产物；字段值必须挂证据或显式标记；**不碰文件系统** |
| 6. Retrieval Service | 混合检索（向量+tsvector+RRF）、可选 rerank、问答编排（无证据不回答） | 查询 → 块/答案+Evidence | 检索结果必须携带可解析到原文的溯源字段 |
| 7. Comparison Engine | 维度选择、逐格取数（仅 confirmed 字段）、对齐归纳、冲突检测、结果版本 | PaperAnalysis 集合 → ComparisonResult | **不得拼接多篇全文喂模型**；综合格必须标 synthesis/inferred |
| 8. Research Notes | 笔记/假设/综述章节 CRUD、版本修订、Markdown 落盘互操作 | 用户/AI 草稿 → ResearchNote | AI 草稿与人工编辑分开标记；假设状态流转留痕 |
| 9. Export Service | 元数据 CSV/JSON、比较矩阵 CSV、综述/笔记 Markdown、purge 前自动导出 | 任意实体 → 导出文件 | 只读其他模块数据，自身无状态 |
| 10. Model Adapter | 唯一模型入口：chat/structured/embed；provider 配置、超时重试、json_schema 分流、调用审计 | messages+schema → 文本/结构化结果/向量 | **不知道任何业务实体**；业务模块禁止绕过它直连端点 |

### 3.1 横切机制：任务与进度

- 所有耗时工作（导入解析/元数据/索引/分析/比较/导出/再锚定）走 **ProcessingJob**（DB 队列 + 进程内 asyncio worker；解析类 CPU/GPU 重任务进**独立进程池**，防止阻塞事件循环）。
- 进度经 SSE 推送（`/api/v1/jobs/{id}/events`）；任务失败原因持久化到 job.error，UI 必须展示（"失败透明"）。
- 任务依赖用 `depends_on_id` 串联（解析→索引），不引入分布式调度。

## 4. 模块依赖规则

```mermaid
flowchart TD
    DM[Document Management<br/>基础层：文件与记录]
    WS[Research Workspace] --> DM
    ME[Metadata Service] --> DM
    PP[PDF Processing] --> DM
    RS[Retrieval Service] --> PP
    AN[Paper Analysis] --> RS
    CE[Comparison Engine] --> AN
    RN[Research Notes] --> RS
    AN & RS & CE & RN --> MODEL[Model Adapter]
    EX[Export Service] -. 只读 .-> DM & AN & CE & RN

    classDef base fill:#e8f5e9,stroke:#2e7d32;
    class DM base;
```

硬性规则（Phase 1 起用 **import-linter** 合约在 CI 中强制）：

> 图中箭头 = "依赖/调用"（A → B 表示 A 依赖 B）。所有模块可共享一个无逻辑的 domain 模型层（SQLAlchemy 模型/Pydantic schema，图中省略，import-linter 为其设白名单例外）；任务编排由 Job Runner/API 层承担，不构成模块间 import。

1. Document Management 不得 import 任何 AI/解析/检索模块（分层最低层之一）。
2. PDF Processing 只能写 ParsedDocument 及下游，禁止写 Paper/PaperFile 的原始字段。
3. Paper Analysis / Retrieval / Comparison / Notes 不得直接触碰文件系统（文件访问只经 Document Management 的存储接口）。
4. Comparison Engine 只能读 **confirmed** 状态的 PaperAnalysisField。
5. Model Adapter 不 import 任何业务模块；业务模块不得绕过 Model Adapter 发起模型请求。
6. Export Service 对其他模块只读。

## 5. 数据流图（导入到沉淀）

```mermaid
flowchart LR
    A[PDF/DOI/arXiv 链接] --> B[Document Mgmt<br/>sha256 去重→blob 只读]
    B --> C[Metadata<br/>首页启发式+外部API<br/>来源/置信度]
    B --> D[PDF Processing<br/>PyMuPDF 锚点层<br/>→Docling 结构层]
    D --> E[分块+双路索引<br/>HNSW+tsvector]
    C & E --> F[阅读/问答<br/>答案+EvidenceReference]
    E --> G[结构化分析<br/>字段级+证据+确认]
    G --> H[比较引擎<br/>逐格取数+冲突检测]
    F & G & H --> I[笔记/综述/假设]
    G & H & I --> J[导出 CSV/MD/JSON]
```

关键不变量：

- 原始 blob 永不被下游修改；任何再加工只产生新的 ParsedDocument/PaperAnalysis 版本。
- 从 EvidenceReference 出发，总能回答："这条 AI 结论来自哪篇论文的哪一页哪一段原文"（或显式标注无原文依据）。

## 6. 时序图 1：论文导入与解析

```mermaid
sequenceDiagram
    actor U as 用户
    participant FE as 前端
    participant API as FastAPI
    participant DM as Document Mgmt
    participant MS as Metadata Service
    participant JR as Job Runner
    participant PP as PDF Processing
    participant DB as PostgreSQL
    participant FS as 文件系统

    U->>FE: 拖入 PDF（可批量）
    FE->>API: POST /papers/import
    API->>DM: 校验+sha256
    DM->>FS: 写 blob（若新文件）
    DM->>DB: Paper+PaperFile+DocumentVersion(v1)
    DM-->>API: paper_id + 去重结果（重复则询问）
    API->>JR: 入队 metadata_job、parse_job(依赖)
    API-->>FE: 202 + job ids
    JR->>MS: 首页文本→DOI/arXiv→外部 API（可失败重试）
    MS->>DB: PaperMetadata（来源+置信度；低置信→待确认队列）
    JR->>PP: PyMuPDF 文本层+章节启发式
    PP->>FS: derived/{paper}/{parsed_id}/...
    PP->>DB: ParsedDocument+Section+Chunk（is_active）
    JR->>PP: Docling 结构层（按需，可选）
    PP->>DB: 新 ParsedDocument 版本→再锚定
    JR->>DB: 索引任务：embedding+tsvector
    JR-->>FE: SSE 进度（逐任务）
    U->>FE: 查看解析质量报告→（必要时）人工修正章节
```

失败处理：解析失败→ParsedDocument(status=failed)+质量降级标记，论文仍可管理（文件永不丢失）；元数据失败→留空+可重试；外部 API 超时→指数退避后标记。

## 7. 时序图 2：多论文比较

```mermaid
sequenceDiagram
    actor U as 用户
    participant FE as 前端
    participant API as FastAPI
    participant CE as Comparison Engine
    participant AN as Paper Analysis
    participant MA as Model Adapter
    participant DB as PostgreSQL

    U->>FE: 选 Topic 内 3–8 篇 + 维度 → 新建比较
    FE->>API: POST /comparisons
    API->>CE: 校验：各论文存在 confirmed 字段？
    alt 缺失
        CE-->>FE: 409 + 缺失清单（引导先完成分析）
    else 通过
        CE->>DB: 建 ComparisonTask
        CE->>AN: 逐维度逐论文取 confirmed 字段值+证据（不喂全文）
        loop 每个维度
            MA->>MA: 对齐归纳（同义归一，如数据集别名）——仅措辞，不改数值
            CE->>DB: 单元格{value, value_from, evidence_ids[]}
            CE->>CE: 冲突检测（数值/结论矛盾→标记双方证据）
        end
        CE->>DB: ComparisonResult(draft, v1)
        CE-->>FE: 矩阵+证据链接
        U->>FE: 逐格检查→裁决冲突→修正（human_override）
        U->>FE: 确认矩阵
        CE->>DB: status=reviewed/locked；可生成跨论文综述格（标 synthesis/inferred）
    end
```

防混淆设计：每格只引用**本论文**字段与证据；模型输入为结构化字段而非全文；跨论文综合单独成格并强制 `inferred` 标记。

## 8. 证据溯源机制（贯穿性设计）

1. **产生**：解析层为每个 chunk 保留 (paper, section, page, char offsets)；分析/比较/问答的每条产出在生成时同步写入 EvidenceReference（含 quote 逐字引文）。
2. **消费**：前端任何 AI 内容旁的"证据"入口 → `GET /evidence/{id}` → 返回页码+bbox+quote → react-pdf 跳页高亮（customTextRenderer 着色）。
3. **降级**：查不到证据的内容一律显示"AI 归纳（无原文依据）"；元数据缺失显示"未提及"，绝不伪造。
4. **存活**：重解析触发 quote 再锚定（DATA-MODEL §6）；文件换版本则证据绑定旧版本，跨版本引用需用户显式发起。

## 9. 外部扩展接口（只约定，不实现）

| 未来扩展 | 接入点 | 约定 |
| --- | --- | --- |
| AI API Gateway | Model Adapter 的 provider 配置 | 新增一个 provider profile（base_url 指向网关）即可，业务零改动；网关故障时切回直连配置 |
| MCP 工具化 | 服务层 | 未来 MCP server 将"导入/检索/问答/取比较矩阵"封装为 MCP tool，内部直接调用服务层函数（服务层是无 Web 依赖的纯 Python 接口，Phase 1 起保持） |
| Local Multi-Agent OS / Agent | 同上 + Model Adapter | Agent 通过 MCP 或 REST 调用；适配层已把"模型"与"业务"解耦，Agent 编排层可在其上叠加而不改现有模块 |
| AIRI（语音/形象交互） | REST API | 例如"念一段论文摘要"= 读接口消费，无反向依赖 |

接口稳定性承诺：`服务层函数签名` 与 `REST /api/v1` 视为内部公开接口，变更需走版本化（/api/v2）。

## 10. 部署形态

```
docker-compose.yml
  postgres (pgvector/pgvector:pg17)     # 必选
  grobid (grobid/grobid)                # 可选 sidecar，Phase 2+ 启用
  translation-server (zotero/...)       # 可选 sidecar
后端 FastAPI：本机 venv 运行（uvicorn）；前端：Vite dev / 静态构建
数据：data/ 目录 + PG volume；备份=pg_dump+blobs 同步
```

理由：个人单机，应用进程无需容器化（保留 GPU 直通与调试便利）；只有有状态服务进容器。

## 11. 技术风险登记表（WP6，15 项）

> 等级：🔴高 🟡中 🟢低。"验收方法"指该风险被控制的可执行判据。

| # | 风险 | 发生原因 | 影响 | 等级 | 预防 | 失败后处理 | 验收方法 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R1 | PDF 解析错误（乱码/缺页） | 加密/损坏/非标准 PDF；扫描件无文本层 | 该论文下游全链不可用 | 🟡 | 导入时探测文本层与页数；失败标 quality=failed | 论文保留可管理状态，错误原因可见；扫描件路线延后（OCR 不承诺） | 金标准集含 2 个异常 PDF，导入不崩溃且状态正确 |
| R2 | 双栏阅读顺序错误 | 几何排序不懂语义分栏 | 段落错序→检索与提取质量下降 | 🔴 | 结构层用 Docling/MinerU 布局模型；**Phase 2 首任务实测定主解析器** | 人工修正章节+分段；低质量标记不进高价值分析 | 金标准 10 篇双栏：段落顺序人工抽查正确率 ≥90% |
| R3 | 数学公式丢失 | 文本层无公式语义；结构层公式还原不稳 | 理论密集论文信息缺失 | 🟡 | 公式区域显式标注"已跳过"，不静默丢弃 | 该论文标记公式受限；需要时人工补笔记 | 抽查含公式论文：UI 明示"公式区域未解析"，无静默丢失 |
| R4 | 表格结构破坏 | 复杂合并单元格/跨栏表 | 实验结果结构化错误 | 🟡 | P2 只承诺"定位+展示"，P3 结构化走 Docling TableFormer 并保留原图对照 | 结构化失败→回退到"图片+题注"展示 | 抽查 10 张表格：结构化成功率与错误可见性达标 |
| R5 | 页码定位不准 | 锚点偏移、解析版本切换 | 证据溯源失效（核心承诺受损） | 🔴 | 锚点存位置+quote 双份；再锚定机制（DATA-MODEL §6） | 匹配失败→stale 警示，不显示错误页码 | 30 条证据抽查：active 锚点定位正确率 ≥95%，stale 必须有警示 |
| R6 | 中文文献元数据缺失 | 中文 DOI 不在 Crossref；OpenAlex 覆盖 ~37% | 中文论文元数据需人工 | 🟡 | PDF 首页启发式为第一来源（含中文版式规则）；UI 显示"未知"而非 0 | 人工补全字段 locked | 中文样本 5 篇：关键字段（题名/作者/年份/来源）≥80% 自动或一键补全 |
| R7 | AI 幻觉 | 模型自由发挥 | 错误"事实"污染研究结论 | 🔴 | 无证据不回答；字段级提取+逐字段证据；Pydantic 校验+schema 约束；低温度 | 用户修正字段（human_override 优先）；分析可重跑 | 问答抽查 30 次 0 次无证据断言；分析字段证据覆盖率可见 |
| R8 | 论文间信息混淆 | 多论文同批喂给模型 | 比较矩阵张冠李戴 | 🔴 | 比较引擎逐格取数（结构化字段），禁止全文拼接；每格证据单向绑定本论文 | 冲突检测高亮+人工裁决 | 比较抽查：每格证据均指向正确论文 100% |
| R9 | 长上下文成本/性能 | 8GB 显存 16K 现实上限；云端费用 | 慢/贵/截断 | 🟡 | 章节 map-reduce；Ollama num_ctx 显式管理防静默截断；云端任务计量 | 分节重跑失败节；超长论文提示 | 50 页论文分析在预算时间内完成且无静默截断（token 计数审计） |
| R10 | 比较错误归纳 | 模型过度概括 | 错误结论进入研究笔记 | 🔴 | 综合格强制 synthesis/inferred；维度固定化；用户确认后 locked | 用户改格 override；版本回退 | 综合格 100% 带 inferred 标记；确认前不得导出为"结论" |
| R11 | 重复导入 | 同文异名/多版本 | 库内冗余、统计失真 | 🟢 | sha256+DOI/arXiv 双重去重（P1）；标题模糊提示（P2） | 合并流程：旧记录软删、证据迁到保留项 | 重复样本导入 100% 被拦截或提示 |
| R12 | 更新后索引不一致 | 重解析/换模型后旧向量残留 | 检索到过期内容 | 🟡 | chunk 与向量同表同事务；任务链 parse→index；embedding_model 块级标记 | 全库 reindex 任务；期间旧索引只读 | 重解析后新旧内容检索对照，0 条过期块命中 |
| R13 | 本地模型能力不足 | 8B 模型提取质量/遵从性有限 | 分析质量低、JSON 解析失败 | 🟡 | schema 约束解码（Ollama GBNF）+Pydantic 校验重试；云端 profile 兜底；r1 蒸馏不用于提取 | 自动切换 provider profile 重试 | 本地提取字段与云端对照抽查：差异可接受或自动降级生效 |
| R14 | 外部 API 不可用 | 限流（Crossref 新政/S2 共享池）/断网 | 元数据缺失 | 🟢 | 全链路缓存；请求限速+退避；多 provider 降级链；**导入不依赖外部 API 成功** | 留空+待确认队列；离线模式完全可用 | 断网导入→解析→问答全流程可用 |
| R15 | 备份与恢复缺失 | 单机数据无兜底 | 数据丢失不可逆 | 🟡 | 备份=pg_dump+blobs；purge 前强制导出；sha256 对账任务 | 恢复演练文档化 | Phase 2 验收：空环境恢复后核心功能可用 |

---

## 12. 技术决策记录（ADR 摘要）

| 决策 | 选择 | 被否方案与原因 |
| --- | --- | --- |
| AD1 | 模块化单体（FastAPI 单进程+PG 容器） | 微服务：个人规模纯负担 |
| AD2 | PG+pgvector 单库 | 独立向量库：双写同步制造索引不一致风险（任务书风险 #12 恰因此而来） |
| AD3 | PyMuPDF 底座+Docling/MinerU 结构层+GROBID 可选 | 单一重型解析器：关键路径不能依赖大模型下载；纯 PyMuPDF：语义结构不足 |
| AD4 | 自研薄模型适配层（OpenAI 兼容+provider 配置） | LangChain/Pydantic AI：超出需要且埋黑盒；Instructor 可选仅替代重试循环 |
| AD5 | DB 队列+进程池 | Celery/Redis：运维成本>收益 |
| AD6 | React+AntD+react-pdf+TanStack Table | Streamlit：证据高亮/矩阵交互表达力不足 |
| AD7 | 证据=位置+quote 双锚定 | 仅位置锚定：解析升级即全线作废 |
| AD8 | AGPL 组件只经进程/文件边界交互 | 代码级复用：许可证传染 |
