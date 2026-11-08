# AI Research Workbench — 数据模型初步设计

- 阶段：Phase 0（数据模型设计，WP5）
- 版本：v0.1（待用户审阅）
- 日期：2026-11-07
- 关联文档：`RESEARCH-WORKBENCH-ARCHITECTURE.md`（模块职责）、`RESEARCH-WORKBENCH-ROADMAP.md`（迁移落地时间）
- 本阶段只做设计，不生成 Alembic 迁移（任务书边界）。

## 1. 建模原则

1. **原始不可变**：原始文件（blob）与用户手工确认的字段永远不被机器产物覆盖；机器产物一律版本化、可丢弃。
2. **三个版本轴**：文件版本（DocumentVersion）、解析版本（ParsedDocument）、分析版本（PaperAnalysis）彼此独立演化，互不覆盖。
3. **证据是一等公民**：任何 AI 产出的字段/句子/单元格，都通过 EvidenceReference 关联到具体 chunk/页码/原文引文；没有证据引用的产出必须显式标 `inferred` 或 `not_found`。
4. **引用靠内容锚定，而非只靠位置**：锚点同时保存"位置（页码/字符偏移）"与"内容（原文引文 quote）"，重解析后可按 quote 再锚定，防止解析版本升级后全部证据作废。
5. **删除是两段式**：软删除（可恢复）→ 显式清理（purge，先导出后执行）。
6. 技术落地：PostgreSQL + SQLAlchemy 2.0 + Alembic；向量列用 pgvector `vector(1024)`（bge-m3）；中文全文检索用应用侧 rjieba 分词写入 `tsvector`（见 TECH-RESEARCH §3）。

## 2. ER 总览

```mermaid
erDiagram
    ResearchWorkspace ||--o{ ResearchTopic : contains
    ResearchWorkspace ||--o{ Paper : contains
    ResearchTopic }o--o{ Paper : groups
    Paper ||--o{ DocumentVersion : "版本链"
    DocumentVersion ||--|| PaperFile : "指向当前文件"
    Paper ||--o| PaperMetadata : "1:1 补全"
    PaperFile ||--o{ ParsedDocument : "解析版本链"
    ParsedDocument ||--o{ PaperSection : "章节树"
    ParsedDocument ||--o{ PaperChunk : "分块+索引"
    PaperSection ||--o{ PaperChunk : "归属"
    Paper ||--o{ PaperAnalysis : "分析版本链"
    PaperAnalysis ||--o{ PaperAnalysisField : "字段级"
    PaperAnalysisField ||--o{ EvidenceReference : "字段证据"
    Paper ||--o{ CitationRelation : "参考文献"
    ComparisonTask }o--o{ Paper : "参与比较"
    ComparisonTask ||--o{ ComparisonResult : "结果版本链"
    ComparisonResult ||--o{ EvidenceReference : "单元格证据"
    ResearchNote ||--o{ EvidenceReference : "笔记锚点"
    Paper ||--o{ EvidenceReference : "指向"
    PaperChunk |o--o{ EvidenceReference : "锚定到块"
    ProcessingJob }o--o| Paper : "作用于"
    PaperAnalysis ||--o{ PaperAnalysis : "superseded_by 版本化"
```

> `PaperAnalysisField` 是为满足"字段级确认/字段级证据"从 PaperAnalysis 拆出的子实体（任务书清单未列出，属必要拆分，理由见 §4.11）。

## 3. 文件存储与数据库的分工

| 位置 | 存什么 | 原则 |
| --- | --- | --- |
| PostgreSQL | 全部结构化数据：元数据、章节、分块、向量、证据、分析、比较、笔记、任务记录 | 唯一查询入口；备份 = pg_dump |
| 文件系统 | 原始 PDF blob（不可变）、解析产物大文件（Docling JSON/Markdown）、导出文件、备份包 | DB 只存相对路径 + sha256 + size，用于完整性校验 |
| 配置目录 | `providers.yaml`、应用配置 | 不入数据库 |

目录布局（`data_root` 可配置，建议不放入任何云同步/杀毒重点监控目录）：

```
data/
  blobs/ab/cd/abcdef0123....pdf          # sha256 命名，两级散列分片，只读
  derived/{paper_id}/{parsed_document_id}/
      docling.json                        # 结构层原始输出（保留可复查）
      paper.md                            # 人类可读导出
  exports/{yyyymmdd_hhmm}_{name}/...      # 用户导出
  backups/pg_xxx.dump                     # pg_dump 目标
```

- **blob 去重**：同一 sha256 只存一份物理文件，多个 PaperFile 可指向同一 blob（重复导入同一 PDF 不占双倍空间）。
- **派生物可再生**：`derived/` 整体可删除后由重解析任务重建；blob 不可再生，备份优先级最高。

## 4. 核心实体设计

> 字段类型为建议值；`_id` 外键、时间戳列（created_at/updated_at）与主键 id 不再重复列出。

### 4.1 ResearchWorkspace（研究工作区）

- 职责：顶层容器 = 一个研究项目（如"实时换脸方向"）。提供隔离边界：所有检索/比较默认不跨 Workspace。
- 核心字段：`name`、`description`、`archived_at`。
- 关系：1—N Topic / Paper / Note / ComparisonTask。

### 4.2 ResearchTopic（研究主题）

- 职责：Workspace 内的主题集合，工作流 2/3/4 的组织载体；替代层级文件夹（PRODUCT-SPEC A5 否决文件夹体系）。
- 核心字段：`workspace_id`、`name`、`description`、`color`、`sort_key`。
- 关系：M—N Paper（桥表 `paper_topic(paper_id, topic_id, added_at, added_by[user|rule])`）。

### 4.3 Paper（论文）

- 职责：逻辑论文（不是文件、不是解析结果）。删除/恢复的作用单位。
- 核心字段：`workspace_id`、`display_title`（用户可见标题）、`status`（unread/skimming/deep_read/archived）、`starred bool`、`doi`、`arxiv_id`（可空唯一索引，去重键）、`content_hash_set`（由 PaperFile 派生的查询视图）、`deleted_at`（软删除）。
- 关系：1—N DocumentVersion；1—0..1 PaperMetadata；1—N PaperAnalysis/CitationRelation/EvidenceReference。
- 去重规则：导入时依次检查 (a) blob sha256 已存在 → 同文件重复；(b) doi/arxiv_id 相同 → 同论文不同文件（询问：新版本 or 忽略）；(c) 标题模糊相似（Phase 2，解析后）→ 提示人工判断。

### 4.4 DocumentVersion（文件版本槽）

- 职责：论文的"第几个文档版本"（v1 预印本 / v2 终稿 / OCR 替换版），让笔记与分析可以绑定到稳定的版本语义上。
- 核心字段：`paper_id`、`version_no`、`label`（如 "arXiv v2"）、`paper_file_id`、`is_current bool`、`origin`（import/replace）。
- 规则：每版恰好对应一个 PaperFile；新版本加入不删除旧版本；分析结果记录其基于的 `document_version_id`。

### 4.5 PaperFile（物理文件记录）

- 职责：一个入库的物理文件（不可变事实）。
- 核心字段：`sha256`（唯一索引）、`original_filename`、`size_bytes`、`mime`、`page_count`、`storage_path`（相对路径）、`has_text_layer bool`（决定是否需要 OCR，OCR 本身延后）。
- 规则：**永不修改、永不删除 blob**；重命名只是改 `original_filename` 的展示别名。

### 4.6 ParsedDocument（解析版本）

- 职责：对某个 PaperFile 的一次解析产出的完整快照；版本链的" Axle"。
- 核心字段：`paper_file_id`、`pipeline`（fast_text / docling / mineru）、`parser_version`、`config_hash`、`status`（queued/running/done/failed）、`quality_grade`（high/low/failed，含失败原因）、`page_count`、`text_stats jsonb`、`content jsonb`（或仅存指针，大对象落 `derived/`）、`markdown_path`、`is_active bool`、`superseded_by_id`。
- 规则：同一文件可并存多个解析版本（不同 pipeline/config），**有且仅有一个 is_active**；切换 active 版本触发证据再锚定（§6）。
- 下游：PaperSection / PaperChunk 均从属于 ParsedDocument，重解析= 新建一套 section/chunk，旧版本保留或按清理策略归档。

### 4.7 PaperSection（章节）

- 职责：章节树节点，结构化提取（Phase 3）的定位骨架。
- 核心字段：`parsed_document_id`、`parent_id`、`level`、`title`、`order_index`、`page_start/page_end`、`char_start/char_end`、`inferred bool`（启发式判断的标记）、`human_modified bool`、`section_kind`（abstract/introduction/methods/experiments/related/conclusion/other，可空）。
- 人工修正：允许合并/改名/重排；修正记录 `human_modified=true` 且重解析时提示"该文件存在人工章节修正"（默认保留人工版，机器版另存）。

### 4.8 PaperChunk（分块与索引单元）

- 职责：检索与证据锚定的最小单元。
- 核心字段：`parsed_document_id`、`paper_id`（冗余，便于过滤）、`section_id`、`chunk_index`、`breadcrumb`（`标题 > 章节 > 小节`）、`text`、`token_count`、`page_start/page_end`、`char_start/char_end`、`embedding vector(1024)`、`tsv tsvector`（rjieba 预分词）、`embedding_model`（如 `bge-m3@sentence-transformers`）。
- 规则：300–500 tokens（TECH-RESEARCH §3.5）；**embedding_model 是块级元数据**——换模型 = 全量重索引（ProcessingJob 类型 `reindex`），禁止混用向量的索引共存。
- 索引：HNSW（cosine）on embedding；GIN on tsv；(paper_id, chunk_index) 唯一。

### 4.9 PaperMetadata（元数据）

- 职责：论文的文献元数据，落实"外部只是辅助、不覆盖用户信息"。
- 核心字段（常规列）：`title`、`authors jsonb`、`year`、`venue`、`venue_type`、`volume/issue/pages`、`abstract`、`keywords jsonb`、`citation_count`、`language`、`pdf_source`（如 arXiv/期刊）。
- 溯源列：`field_provenance jsonb`（`{title: {source: crossref, confidence: high, fetched_at}}`）、`locked_fields jsonb`（用户确认过的字段名集合）、`suggested_fields jsonb`（低置信外部命中的影子字段，待人工采纳）。
- 规则：合并顺序 **manual > locked > 高置信外部 > pdf 启发式**；`citation_count` 刷新写新值+刷新时间，不覆盖历史（历史进 jsonb 数组或日志表）。
- 中文论文：title/venue 等以 PDF 首页启发式为第一来源；`citation_count` 对查不到的显示 unknown（NULL），不填 0。

### 4.10 EvidenceReference（证据引用）

- 职责：**整个系统的溯源中枢**——任何 AI 产出（分析字段/比较单元格/问答句子/笔记）到原文的回溯链接。
- 核心字段：`source_kind`（analysis_field/comparison_cell/qa_answer/research_note）、`source_id`、`field_path`（如 `methods.datasets.0.name`）、`paper_id`、`document_version_id`、`parsed_document_id`、`section_id`、`chunk_id`（可空）、`page_no`、`char_start/char_end`、`bbox jsonb`（可空）、`quote`（**原文逐字引文**）、`locator_status`（active/stale/lost）、`anchor_confidence`、`verified_by_user bool`。
- 规则：
  - 一条产出可引用多条证据（跨论文比较单元格 = 每篇论文一条）；
  - `quote` 必存——它是重解析后再锚定（§6）的依据，也是 UI 中"查看原文"的直接展示文本；
  - 问答/综述中"无证据支持的句子"不允许产生 EvidenceReference，而是被标记 `inferred`（在产出侧标注，不伪造证据行）。

### 4.11 PaperAnalysis（分析版本）+ PaperAnalysisField（分析字段）

- PaperAnalysis 职责：对某 Paper 的一次结构化分析运行。
  - 核心字段：`paper_id`、`document_version_id`、`parsed_document_id`、`schema_version`（字段定义的版本）、`model_profile`（如 `deepseek`）、`prompt_version`、`status`（draft/partial/confirmed）、`superseded_by_id`、`stats jsonb`（各字段证据覆盖率等）。
- PaperAnalysisField 职责：**字段级**的提取值与确认状态（比较引擎只消费 confirmed 字段——PRODUCT-SPEC C 组设计）。
  - 核心字段：`analysis_id`、`field_key`（如 `research_question`、`methods.datasets`）、`value_json`、`extraction`（**stated / inferred / not_found**）、`confidence`、`status`（draft/confirmed/corrected）、`human_override bool`、`override_note`。
  - 证据：每个 field 通过 EvidenceReference(`field_path`=field_key 关联) 挂证据；`inferred` 与 `not_found` 无证据行。
- 版本化：重跑分析=新 PaperAnalysis（+字段集），旧版保留标记 superseded；用户字段级修正优先于任何重跑（重跑任务遇到 `human_override=true` 的字段默认跳过，可显式选择覆盖）。

### 4.12 ComparisonTask / ComparisonResult

- ComparisonTask：`workspace_id`、`topic_id`（可空）、`title`、`dimensions jsonb`（所选维度）、`paper_ids jsonb`（或桥表）、`status`。
- ComparisonResult（版本链）：`task_id`、`version_no`、`status`（draft/reviewed/locked）、`matrix jsonb`（cell = {paper_id, dimension, value, value_from(field_key), evidence_ids[], flags[conflict/human_override/…], synthesis bool}）、`conflicts jsonb`。
- 规则：
  - 单元格值来自各论文 **confirmed** 字段；`synthesis=true` 的格子（跨论文归纳）必须标 `inferred`，与事实格视觉区分；
  - 用户修改格子 → `human_override=true`，AI 重算永不覆盖；
  - 新论文加入 → 产出**新版本** ComparisonResult，旧版本保留（工作流 5 的"保留历史版本"）。

### 4.13 ResearchNote（研究笔记）

- 职责：一切"人写的/人采纳的"沉淀文本：阅读笔记、综述章节、假设、方法记录、综述文档。
- 核心字段：`workspace_id`、`kind`（reading_note/review/hypothesis/method_record/summary）、`paper_id`（可空）、`topic_id`（可空）、`title`、`content_md`、`status`（对 hypothesis：draft/adopted/verifying/closed；其余：draft/final）、`status_history jsonb`、`origin`（human/ai_draft）。
- 版本化：轻量修订表 `ResearchNoteRevision(note_id, rev_no, content_md, edited_by[human|ai], created_at)`，人工编辑保留 AI 原稿 diff（工作流 4 要求）。
- 互操作：笔记同时落盘为标准 Markdown 文件（frontmatter+相对链接）供 Obsidian/Logseq 直接索引（TECH-RESEARCH §6.3）。

### 4.14 CitationRelation（引用关系）

- 职责：论文参考文献列表的结构化记录（Phase 3 基础；GROBID/启发式解析）。
- 核心字段：`paper_id`（引用者）、`position_index`、`raw_text`、`parsed jsonb`（authors/title/year/venue）、`cited_doi`、`cited_arxiv_id`、`cited_paper_id`（若被引论文也在库内 → 可建库内引用图）、`parse_source`（grobid/heuristic/manual）。
- 规则：解析失败的条目保留 `raw_text` 不丢弃。

### 4.15 ProcessingJob（后台任务）

- 职责：所有异步工作（导入/元数据/解析/索引/分析/比较/导出/重索引）的统一记录——DB 队列+审计日志双重身份。
- 核心字段：`workspace_id`、`job_type`、`entity_type/entity_id`、`payload jsonb`、`status`（queued/running/succeeded/failed/cancelled）、`progress numeric`、`stage text`、`error jsonb`、`attempt int`、`priority`、`depends_on_id`（任务链：parse→index）、`worker_pid`、`started_at/finished_at`。
- 规则：可重试（attempt 上限+指数退避）；失败必须落 `error` 明细供 UI 展示（PRODUCT-SPEC"失败透明"原则）；历史任务按保留期清理（默认 90 天）。

## 5. 版本化策略汇总

| 内容 | 是否版本化 | 机制 |
| --- | --- | --- |
| 物理文件 | 不可变 | sha256 blob + PaperFile 追加式记录 |
| 文档版本（同一论文的不同文件） | 是 | DocumentVersion 链，is_current |
| 解析结果 | 是 | ParsedDocument 版本链（pipeline+parser_version+config_hash），is_active |
| 章节/分块 | 随解析版本 | 从属于 ParsedDocument，重解析=新集合 |
| AI 结构化分析 | 是 | PaperAnalysis 版本链 + 字段级 human_override |
| 比较结果 | 是 | ComparisonResult 版本链 |
| 笔记 | 轻量修订 | ResearchNoteRevision |
| 元数据 | 不版本化，但可溯源 | field_provenance + locked_fields；citation_count 保留刷新历史 |
| 用户手工修改 | 永远最高优先级 | human_override / locked_fields / human_modified 标记 |

## 6. 证据锚点与再锚定策略（防"页码漂移"）

问题：解析版本升级（换 pipeline、改配置）后，旧证据的 chunk/字符偏移可能失效。

策略：

1. 证据锚点同时存 **位置**（page_no/char offsets/chunk_id）与 **内容**（quote 逐字引文）。
2. 新 ParsedDocument 设为 active 时，触发 `reanchor` 任务：对每条证据按 quote 在新文本中做精确→近似（编辑距离阈值）匹配，优先在同页附近搜索。
3. 匹配成功 → 更新 chunk_id/char offsets/section_id，`locator_status=active`，保留 `reanchor_history jsonb`；失败 → `locator_status=stale`（UI 警示"原文位置待确认"，quote 仍可见，不显示错误页码）。
4. 文件整体更换（新 DocumentVersion）不自动再锚定——新旧版本语义不同，证据明确挂在 `document_version_id` 上，跨版本引用由用户显式发起。

## 7. 数据生命周期（导入 → 归档）

```mermaid
flowchart LR
    A[导入] --> B[Paper+PaperFile+DocumentVersion]
    B --> C[元数据任务<br/>PaperMetadata]
    B --> D[解析任务<br/>ParsedDocument+Section+Chunk]
    C --> E
    D --> E[索引任务<br/>embedding+tsv]
    E --> F[问答/检索<br/>EvidenceReference]
    E --> G[结构化分析<br/>PaperAnalysis(+Field)]
    G --> H[比较<br/>ComparisonTask/Result]
    F & G & H --> I[笔记/综述/导出<br/>ResearchNote/exports]
    I --> J[软删除 deleted_at]
    J -->|purge| K[清索引/清blob/清行]
```

索引一致性规则（对应任务书风险 #12）：

- chunk 与向量**同表同行**（无独立向量库），入库/删除天然原子；
- 解析任务成功后自动串联索引任务（`depends_on_id`），失败不产生半索引状态（事务边界=每任务一个）；
- 换 embedding 模型 → 全库 `reindex` 任务 + 期间旧索引只读可用，完成后原子切换 `embedding_model` 标记。

## 8. 删除与恢复策略

**软删除 Paper**（默认，可撤销）：

- `deleted_at` 置位；所有列表/检索/比较/问答默认排除；
- 数据全保留（含向量索引——保证"撤销"瞬时生效）；
- Topic 成员关系保留但显示为"已删除论文"占位。

**Purge（显式两步：先自动导出该论文全部关联 JSON/文件 → 用户确认 → 执行）**：

1. 删 EvidenceReference 中指向该论文的行；受影响的比较结果格标记 `stale`（结果版本保留）；
2. 引用该论文的 ResearchNote **不删**，锚点置 `lost`，笔记正文保留；
3. 删该 Paper 的 PaperAnalysis(+Field)、CitationRelation、ParsedDocument(+Section/Chunk，含向量)；
4. 删 DocumentVersion/PaperFile 行；blob 仅当无其他 PaperFile 引用同一 sha256 时从磁盘移除（GC）；
5. 最后删 Paper/PaperMetadata 行；全过程记入审计日志（job_type=purge）。

**备份与恢复**：

- 备份 = `pg_dump` + `data/blobs/`（必）+ `data/derived/`（可选，可重建）；
- 恢复演练纳入 Phase 2 验收（ROADMAP）：空库+空目录恢复后，论文列表/阅读/检索可用，derived 可由重解析重建；
- 完整性校验：PaperFile.sha256 与磁盘文件定期对账（后台低频任务）。

## 9. 与任务书实体清单的对照

| 任务书实体 | 本设计 | 说明 |
| --- | --- | --- |
| ResearchWorkspace / ResearchTopic / Paper / PaperFile / ParsedDocument / PaperSection / PaperChunk / EvidenceReference / PaperAnalysis / ComparisonTask / ComparisonResult / ResearchNote / CitationRelation / ProcessingJob | 一一对应 | 见 §4 |
| PaperMetadata | 对应 | 增加 provenance/locked/suggested 三组溯源机制 |
| DocumentVersion | 对应 | 作为 Paper 与 PaperFile 之间的"版本槽"，承载多文件版本语义 |
| （新增）PaperAnalysisField | 拆分自 PaperAnalysis | 字段级确认与字段级证据的必要载体，避免整块 jsonb 无法逐字段确认 |
| （新增）paper_topic / ResearchNoteRevision | 桥表/修订表 | M2N 与笔记版本化的常规实现 |
