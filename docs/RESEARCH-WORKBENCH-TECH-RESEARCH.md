# AI Research Workbench — 技术调研报告

- 阶段：Phase 0（技术方案调研，WP3 + WP8）
- 版本：v0.1（待用户审阅）
- 调研日期：2026-11-07
- 关联文档：`RESEARCH-WORKBENCH-PRODUCT-SPEC.md`、`RESEARCH-WORKBENCH-ARCHITECTURE.md`

## 0. 调研方法与信息核实说明

- 调研环境约束：Windows 11、RTX 5060 8GB、Docker Desktop 可用、Python 3.14 已安装（项目 venv 可锁定其他版本）、可经 hf-mirror 下载 HuggingFace 模型、个人单用户（数白数千篇论文规模）。
- 所有版本号、许可证、限流数值均经官方 GitHub 仓库 / 官方文档 / PyPI / HuggingFace 页面核实（2026-11-07），关键事实附来源链接。
- **凡标 ⚠️待确认 的内容，不得当作已核实事实使用**；进入对应 Phase 前需完成验证（已列入 ROADMAP 的验证任务）。
- 本文档结论基于"个人项目、证据优先、维护成本可控"三个约束，任何方案取舍都以 PRODUCT-SPEC §3 的产品原则为准绳。

---

## 1. PDF 与论文解析方案比较

### 1.1 方案对比总表

| 方案 | 许可证 | 版本与活跃度（核实） | Python/Windows | 双栏/章节 | 表格 | 公式 | 页码锚定 | 参考文献 | 来源 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **PyMuPDF** | AGPL-3.0 / 商业双许可 | 2.1（2026-11-02），持续发版 | 3.11–3.15，abi3 wheel 覆盖 3.13/3.14 | 几何排序（`sort=True`），无语义多栏检测 | 页级表格定位（pymupdf4llm 已并入 2.x 主包） | 不识别 | **最强**：页码原生，rawdict 字符级 bbox，`search_for` 命中矩形 | 无 | [PyPI](https://pypi.org/project/PyMuPDF/)、[textpage 文档](https://pymupdf.readthedocs.io/en/latest/textpage.html) |
| **Docling** | MIT | 2.148.0（2026-11-05），极活跃 | ≥3.10，classifier 列至 3.14；依赖 torch，支持 CUDA | 布局模型+阅读顺序；标准双栏有已知 issue [#2201](https://github.com/docling-project/docling/issues/2201) | TableFormer 结构化重建 | 检测并转 LaTeX | **ProvenanceItem = {page_no, bbox, charspan}**，原生对口 | 无专项 | [PyPI](https://pypi.org/project/docling/)、[DoclingDocument 参考](https://docling-project.github.io/docling/reference/docling_document/) |
| **Marker** | 代码 Apache-2.0（2026-04 起，原 AGPL）；权重 Open RAIL-M（<\$5M 营收/融资免费） | 2.1.0（2026-10-29），活跃 | ≥3.10；需 torch；2.x 推理走 vLLM 或 llama.cpp | surya 布局模型（细节 ⚠️待确认） | ⚠️待确认 | ⚠️待确认 | JSON 输出（锚定字段 ⚠️待确认） | 无 | [PyPI](https://pypi.org/project/marker-pdf/)、[repo](https://github.com/datalab-to/marker) |
| **Unstructured** | Apache-2.0 | 0.27.37（2026-11-06），极活跃 | **不支持 Python 3.14**（≥3.11,<3.14） | fast=pdfminer 几何；hi_res=视觉模型 | hi_res 支持 | 无专项 | hi_res 可输出元素 bbox | 无 | [PyPI](https://pypi.org/project/unstructured/)、[策略文档](https://unstructured.readthedocs.io/en/main/best_practices/strategies.html) |
| **GROBID** | Apache-2.0 | 0.9.0；grobid-client-python 2026-10 活跃 | Java 服务，Docker 镜像 linux/amd64 约 9.6GB，RAM 推荐 4GB+ | 全文 TEI 分节结构 | 一般 | 不处理 | TEI 输出（页级锚定细节 ⚠️待确认） | **最强**（TEI/BibTeX） | [文档](https://grobid.readthedocs.io/en/latest/Introduction/)、[Docker](https://grobid.readthedocs.io/en/latest/Run-Grobid/Run-with-Docker/) |
| **MinerU** | 自定义许可（Apache 2.0 + 附加条件，3.1.0 起替代 AGPL；个人使用无碍，附加条件原文 ⚠️待确认） | 4.1.7（2026-11-04），极活跃 | ≥3.11,<3.15，Win/Linux/macOS；pipeline 后端 CPU 可跑，VLM 后端约 8GB VRAM | 布局模型，**中文论文口碑最佳** | 支持 | 支持 | Markdown/JSON（bbox 锚定字段 ⚠️待确认） | 无专项 | [PyPI](https://pypi.org/project/mineru/)、[changelog](https://opendatalab.github.io/MinerU/reference/changelog) |
| Nougat | MIT | 最后实质提交 2023-10，**停滞** | 英文为主 | — | — | LaTeX 强 | 弱 | — | [repo](https://github.com/facebookresearch/nougat) |

### 1.2 各方案评估

- **PyMuPDF**：任何管线的底座。零模型依赖、秒级启动、字符级几何信息（rawdict 的 char bbox/origin）+ `search_for` 是"引用跳回原文页码+高亮矩形"交互的最可靠实现手段。缺陷：无语义结构理解，双栏阅读顺序靠几何排序，跨栏段落拼装需要自己写规则。许可证 AGPL-3.0——本项目为不分发、不对外提供服务的个人本地应用，AGPL 开源义务不触发（条款自行确认为准，见风险表）。
- **Docling**：结构层首选。MIT + 活跃度最高 + 章节层级/TableFormer 表格/公式转 LaTeX，且 **ProvenanceItem（page_no/bbox/charspan）与本项目"页码级证据锚定"需求精确对口**。缺陷：依赖 torch（依赖体积大、模型首次需下载）；标准双栏阅读顺序有已知 issue，**必须用自己的论文集抽样实测**。
- **Marker**：与 Docling 同定位的端到端解析器，2026 年代码已转 Apache-2.0。但 2.x 推理依赖 vLLM/llama.cpp，8GB 卡上的表现待实测，provenance 能力不如 Docling 明确。定位：备选对照，不作首选。
- **Unstructured**：通用文档摄入管道（20+ 格式），学术双栏顺序与参考文献解析非其强项，且不支持 Python 3.14。除非未来要统一处理 PPT/HTML 等格式，否则本项目收益有限。**不采用**。
- **GROBID**：学术首页元数据与参考文献解析的事实标准（TEI XML + REST）。Docker 官方支持，Docker Desktop 可跑，代价是 ~9.6GB 镜像 + 一个 Java 服务的运维。**作为可选增强引入，不进关键路径**（关键路径不能依赖一个 9.6GB 的外部容器才能启动）。
- **MinerU**：中文论文解析口碑最佳；4.x 基础安装用 ONNX+llama.cpp（不必强绑 torch），VLM 后端约 8GB 显存恰好匹配 RTX 5060。自定义许可证对个人使用无碍。**作为中文论文的结构层候选**，与 Docling 用真实语料对照后择一为主。
- **Nougat**（停滞）不采用；**pix2text**（部分模型商业授权）仅在未来需要公式 OCR 补丁时再评估。

### 1.3 推荐解析管线（分层）

```
第 0 层  快速文本+锚点层（全量执行，秒级）     PyMuPDF 2.x
         → 带页码的文本层、字符级锚点、首页文本（元数据提取输入）、全文检索兜底
第 1 层  高质量结构层（按需执行，分钟级）      Docling（首选）/ MinerU（中文对照候选）
         → 章节树、表格结构、公式标注；provenance 映射回页码
第 2 层  元数据/参考文献层（可选 sidecar）     GROBID（Docker，Phase 2+ 按需启用）
         → 首页元数据精修、参考文献列表解析（CitationRelation 数据来源）
```

设计要点：

1. 第 0 层是**关键路径**：不依赖任何模型下载与 GPU，保证导入后立即可用（阅读、检索、锚点）。
2. 第 1 层产出**独立的解析版本**（ParsedDocument），与第 0 层并存、可对比、可整版丢弃重跑；结构层数据通过页码回写到第 0 层锚点体系。
3. 第 2 层失败不影响 1/0 层；GROBID 不可用时元数据链路降级为"PDF 启发式 + 外部 API"（见 §2）。
4. 双栏阅读顺序质量是本项目的命门，Phase 2 第一项任务就是用 10–20 篇代表性论文（含中文、含双栏、含表格密集型）对 Docling/MinerU 做对比实测，再锁定主解析器。

---

## 2. 文献元数据方案比较

### 2.1 API 对比总表

| API | 免费/Key | 限流（官方数值，核实） | 覆盖 | 引用数据 | 中文覆盖 | 来源 |
| --- | --- | --- | --- | --- | --- | --- |
| **Crossref REST** | 免费，无需 key | 2025-12-01 起：public 单条 5 req/s、列表 1 req/s；polite 池（mailto）单条 10 req/s、列表 3 req/s | ~1.8 亿 DOI 记录 | is-referenced-by-count（Crossref 内部） | 低（中文期刊 DOI 多注册于中文 DOI/ISTIC，非 Crossref） | [限流公告](https://www.crossref.org/blog/announcing-changes-to-rest-api-rate-limits)、[REST API 文档](https://github.com/CrossRef/rest-api-doc) |
| **OpenAlex** | 免费，无需 key（免费额度 100k credits/天） | ≤100 req/s；单条 1 credit、列表 10 credits | ~2.5 亿实体，含 arXiv 等预印本 | cited_by_count + counts_by_year | 低–中（实测约 37% 中文期刊、24% 文章） | [限流与认证](https://github.com/ourresearch/openalex-docs/blob/main/how-to-use-the-api/rate-limits-and-authentication.md)、[Work 对象](https://github.com/ourresearch/openalex-docs/blob/main/api-entities/works/work-object/README.md) |
| **Semantic Scholar Graph** | 免费；建议申请 key | 无 key：全体未认证用户共享 1000 req/s（**实际 429 频繁**）；有 key 入门档 1 RPS | CS/医学强，TLDR 特色 | citationCount/referenceCount/influential | 中（CS 中文部分收录） | [官方 API 页](https://www.semanticscholar.org/product/api) |
| **arXiv API** | 免费，无需 key | 官方建议 3 秒/次；单次 ≤2000 条 | 仅 arXiv 预印本 | **无** | 无（英文） | [API 手册](https://info.arxiv.org/help/api/user-manual.html) |
| **Zotero translation-server** | 免费，AGPL-3.0，本地 Docker | 本地服务无限流 | 900+ 站点 translator；DOI/ISBN/PMID/arXiv ID → 元数据 | 无 | 依赖站点 translator（CNKI 有，效果 ⚠️待确认） | [repo](https://github.com/zotero/translation-server)、[Zotero 本地 API](https://www.zotero.org/support/dev/web_api/v3/local_api) |

客户端库：`habanero`（Crossref，MIT，活跃）、`pyalex`（OpenAlex，MIT，活跃）均已核实；注意 `query.title` 已废弃，标题匹配用 `query.bibliographic`（Crossref 官方说明）。

### 2.2 推荐查询链路

```
输入：PDF 首页提取的 DOI/arXiv ID/标题/作者（本地优先，带缓存）
1. 有 DOI  → Crossref /works/{doi}（polite pool）
2. arXiv   → arXiv API（3s 间隔）补类别/版本；引用数统一走 OpenAlex
3. 无 DOI  → 标题降级链：
   a. OpenAlex search（校验作者+年份一致才采纳）
   b. Crossref query.bibliographic（只接受最高分且作者/年份一致，否则标"低置信"）
   c. 可选：S2（需 key，1 RPS）补 TLDR/引用
4. 全链路结果写入"来源 + 置信度"；低置信命中永不自动写回，进入人工确认队列
```

落地原则（对应任务书约束"外部元数据只能作为辅助"）：

- 数据模型把**用户原始/人工字段**与**外部补全字段**分开（详见 DATA-MODEL §PaperMetadata 的 source/confidence 设计）；外部命中只填充空字段或写 `suggested_*` 影子字段，永不覆盖用户已确认信息。
- 引用数等易变数据定期刷新而非覆盖式更新，并记录刷新时间与来源 API。

### 2.3 中文文献缺口的诚实结论

CS/AI 中文期刊（CNKI/万方体系）在上述所有 API 中覆盖都差，且**没有可替代 CNKI 的免费结构化 API**：中文期刊 DOI 主要注册在中文 DOI（ISTIC/万方运营），Crossref 基本查不到；OpenAlex 实测仅收录约 37% 中文期刊。应对策略：

1. 中文论文以 **PDF 首页内嵌信息**（中文论文首页通常含期刊名/年卷期/DOI）为第一来源；
2. 引用数等字段对中文条目显示"未知"而非 0；
3. 少量人工补充可借 translation-server 的站点 translator；
4. 该缺口写入风险表（ARCHITECTURE §10 R6）。

### 2.4 GROBID / translation-server 的角色

- **GROBID**（可选 sidecar）：PDF 原生解析质量最高的元数据/参考文献来源，Phase 2+ 引入，与外部 API 互为补充（GROBID 解析原文 → API 补全引用数等）。
- **Zotero translation-server**（可选 sidecar）：标识符→元数据的格式转换器（`/search` 只认标识符不认标题），本地 Docker 运行，无云端配额依赖。**可选项而非必需项**——不引入 Docker 侧车时，用 Crossref/OpenAlex 结果自行组装即可。
- **Zotero 主程序**：只经本地 API（localhost:23119，读）与导出文件交互，绝不复制其代码（AGPL 传染）。

---

## 3. RAG 与检索方案比较

### 3.1 向量方案对比

| 方案 | 许可证 | 部署形态 | 混合检索 | 元数据过滤 | 增量/删除 | 运维成本 | 来源 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **pgvector 0.8.7** | PostgreSQL License | PG 扩展；官方镜像 `pgvector/pgvector:pg17` | 无原生 BM25；dense+tsvector+RRF（社区标准模式，见 3.4） | SQL WHERE（最强） | 原生 SQL，HNSW 支持高效插入 | **最低**（单库单备份单事务） | [GitHub](https://github.com/pgvector/pgvector)、[镜像](https://hub.docker.com/r/pgvector/pgvector) |
| Qdrant | Apache-2.0 | 独立服务；1.20（2026-10）新增 BM25 | 稀疏向量一等公民 | Payload 过滤强 | 原生支持 | 中（多一个常驻服务） | [GitHub](https://github.com/qdrant/qdrant) |
| Chroma 1.5.9 | Apache-2.0 | 嵌入式/服务 | 仅 `$contains` 子串过滤（官方文档确认） | 中 | 支持 | 低–中 | [PyPI](https://pypi.org/project/chromadb)、[FTS 文档](https://docs.trychroma.com/docs/querying-collections/full-text-search) |
| FAISS | MIT | 纯库，无服务/无元数据层 | 无 | **不原生支持**（需自建元数据层+后过滤） | 需自管 ID 映射 | 表面低实际高 | [GitHub](https://github.com/facebookresearch/faiss) |
| ParadeDB pg_search | **AGPL-3.0** | 官方不支持 Windows，需额外容器 | 原生 BM25 | 强 | 支持 | 中 | [GitHub](https://github.com/paradedb/paradedb) |

> ⚠️安全注记：pgvector 0.8.2（2026-02）修复了 CVE-2026-3172（并行 HNSW 构建越界），部署时使用 ≥0.8.2 镜像（当前 0.8.7）。

### 3.2 结论：直接用 PostgreSQL + pgvector，不引入独立向量库

理由（对齐任务书"不要因为技术新颖性增加数据库"）：

1. **规模在舒适区**：数千篇论文 ≈ 数十万块，单机 HNSW 毫秒级（量级判断，非基准数据）。
2. **证据溯源是关系型任务**：chunk → paper → 页码/章节 → 引文，全是 JOIN + WHERE；pgvector 同库完成，独立向量库需要双写同步，反而制造索引不一致风险（正是任务书风险 #12）。
3. **单库=单备份、单事务**：论文入库与索引原子提交；增量更新就是 UPSERT。
4. 技能匹配（已有 PG 实践），无新增运维对象。

**重新评估触发条件**（满足任一再考虑）：索引到百万块级；需要原生 BM25 且不接受 tsvector 方案（届时 Qdrant 1.20+ 是最直接替代）；出现多用户并发写入需求。

### 3.3 中文全文检索（Windows 约束下的落地路径）

| 路径 | Windows 可用性 | 结论 |
| --- | --- | --- |
| zhparser / pg_jieba 本机安装 | 无官方预编译，需自行编译 | 仅限 Docker 内 |
| **应用侧 rjieba-py 分词 → 写 tsvector（simple 配置）** | 纯 Python/Rust 绑定，零编译 | **首选** |
| ParadeDB pg_search | Windows 不支持 + AGPL | 不值得引入 |

- jieba（MIT）多年未发版且有 Python 3.12 兼容问题 → 改用 **rjieba-py**（Rust 绑定，MIT，活跃，[GitHub](https://github.com/messense/rjieba-py)）。
- 若希望分词在库内完成，可用 Docker 合并镜像（pgvector + zhparser），复杂度更高，列为备选。

### 3.4 Embedding / Reranker

| 模型 | 许可证 | 规格 | 角色 |
| --- | --- | --- | --- |
| **BAAI/bge-m3**（首选） | MIT | 1024 维 dense + sparse + ColBERT，8K 上下文，多语 | 主 embedding；Ollama 官方库有 bge-m3（~1.2GB），8GB 卡占用约 2–2.5GB（估算） |
| intfloat/multilingual-e5-large | MIT | 1024 维，512 tokens | 备选 |
| **BAAI/bge-reranker-v2-m3** | Apache-2.0 | ~568M cross-encoder | reranker；sentence-transformers CrossEncoder 或 FlagEmbedding 本地跑 |

调用方式权衡（已核实）：

- **Ollama `/v1/embeddings`**：省事、进程隔离；但 GGUF 量化与 HF 原模型输出不一致、批量吞吐低（SBERT 官方称其批量优化快 2.6–6.7 倍）、**拿不到 bge-m3 的 sparse 输出**。
- **sentence-transformers**：与 HF 精确一致、真批量、可取 sparse；代价是自管模型加载与显存。
- **结论**：入库索引（批量）用 sentence-transformers；交互式临时 embedding 可走 Ollama。两者输出不同 ⇒ **embedding 模型与调用方式必须作为索引元数据记录**，换模型即触发重索引。
- **Reranker 不能走 Ollama**：Ollama 无 rerank 端点（issue [#3368](https://github.com/ollama/ollama/issues/3368) 自 2024 开放至今），必须 sentence-transformers/FlagEmbedding。Reranker 定位为 Phase 2 末的可选增强（先测检索质量，有明确缺口再上）。

### 3.5 混合检索与分块

- **混合检索模式**（dense + tsvector 两路 + RRF 融合，k=60）：为 Supabase 官方文档背书的社区标准做法（[Hybrid Search](https://supabase.com/docs/guides/ai/hybrid-search)），pgvector 维护者本人也撰文介绍同一模式。管线：
  `rjieba 分词 → (1) HNSW cosine top50 + (2) tsvector top50 → SQL RRF 融合 → [可选 rerank top50→top10] → 返回带溯源字段`
- **分块策略**：章节感知分块 + 标题面包屑注入（`论文标题 > 章节 > 小节`），子块 300–500 tokens（AWS 分块指南与多来源引用的常用区间；bge-m3 的 8K 上下文允许更大块，但检索粒度以 300–500 为佳）；每块记录 (paper, section, page, char offsets) 溯源四元组——这是证据定位的数据基础。

---

## 4. 模型接入方案比较

### 4.1 Provider 配置表

| 项 | Ollama（本地） | DeepSeek（云端） | 百炼/DashScope（云端） | 未来 Gateway（参考 OpenRouter） |
| --- | --- | --- | --- | --- |
| base_url | `http://localhost:11434/v1` | `https://api.deepseek.com` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 自建或 `https://openrouter.ai/api/v1` |
| 协议 | OpenAI 兼容：/v1/chat/completions、/v1/embeddings（官方声明部分兼容） | OpenAI 兼容 | OpenAI 兼容（改三参数即可） | 统一 OpenAI 兼容 |
| json_schema | **支持**（`response_format=json_schema`；GBNF 约束解码，本地强制生效；自 v0.5.0 起） | **仅 json_object**（需提示词含"json"） | **json_object 与 json_schema 均支持** | 透传 |
| 上下文 | 模型原生 32K–128K，但服务端默认 num_ctx=4096（<24GB 显存），**超限静默截断** | 128K（V3.2 代；V4.1 ⚠️待确认） | 128K–256K（随快照） | 取决于后端 |
| 费用量级 | 免费 | 极低（V3.2 约 \$0.28/M 输入、\$0.42/M 输出） | qwen-plus 级 ¥0.8–12/M 输入（阶梯） | 后端+加成 |
| 角色定位 | 离线/隐私/零成本默认档 | 中文提取与 QA 的高性价比主力 | 结构化输出约束最完善的备选 | 多 provider 聚合时再引入 |

来源：[Ollama OpenAI 兼容](https://docs.ollama.com/api/openai-compatibility)、[结构化输出](https://ollama.com/blog/structured-outputs)、[上下文长度](https://docs.ollama.com/context-length)、[DeepSeek 文档](https://api-docs.deepseek.com/)、[DeepSeek JSON](https://api-docs.deepseek.com/guides/json_mode)、[百炼兼容模式](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope)、[百炼结构化输出](https://help.aliyun.com/zh/model-studio/qwen-structured-output)。

> ⚠️待确认：2026-11 的 DeepSeek 官方文档只列 `deepseek-flash`/`deepseek-v4-pro`，`deepseek-chat` 旧名是否仍路由需接入时以控制台模型列表为准——适配层必须把"模型名"做成配置而非硬编码，正是为此。

### 4.2 8GB 显存现实约束（估算值，需实测校准）

1. 8B q4 权重 ≈ 5GB，系统/桌面占 1–1.5GB ⇒ 可用余量仅 ~2–3GB 给 KV cache。
2. KV cache（fp16，Qwen3-8B 量级 ≈144KB/token）⇒ **现实上限约 16K 上下文**（32K 需 KV 量化 q8_0 且仍紧张）。
3. Ollama num_ctx 默认 4096 且**静默截断** ⇒ 适配层必须显式设置并校验 `num_ctx`。
4. keep_alive 默认 5 分钟卸载 ⇒ 常驻任务显式设置，避免反复加载权重。
5. 长输出必须流式或显式 timeout（120–300s），否则易触发客户端超时。
6. 推理型模型（deepseek-r1 蒸馏）思维链使输出 token 数倍增，**不适合字段提取**（小尺寸蒸馏版 schema 遵从性差）；仅在难题 QA 可选。

### 4.3 适配层设计（对应用户要求"预留 API 接口，方便以后接 API 或本地 Ollama"）

**推荐：自研薄适配层**（约 100–200 行），不引入重型框架：

```
providers.yaml（配置驱动，运行时切换，不改代码）
  - name: ollama-local      base_url: http://localhost:11434/v1   api_key: -
  - name: deepseek          base_url: https://api.deepseek.com    api_key: ${DEEPSEEK_API_KEY}
  - name: qwen-dashscope    base_url: https://dashscope.aliyuncs.com/compatible-mode/v1
  - name: ai-gateway        base_url: http://localhost:8xxx/v1    （未来 AI API Gateway 预留位）

ModelClient 接口（内部唯一模型入口，业务模块只依赖此接口）：
  chat(messages, *, model_profile, schema=None, temperature, timeout) -> str
  structured(messages, *, schema: type[BaseModel], model_profile) -> BaseModel
  embed(texts, *, model_profile) -> list[vector]
```

- 协议统一走 **OpenAI 兼容**（openai SDK 多 base_url 实例）；Ollama/DeepSeek/DashScope/未来 Gateway 全覆盖，与"AI API Gateway Lab"的衔接方式就是**换一个 base_url 配置**。
- **结构化输出链路**：Pydantic v2 定义 schema → `model_json_schema()` 按端点分流（Ollama/DashScope 走 `json_schema` 强约束；DeepSeek 降级 `json_object`+schema 入提示词）→ Pydantic 校验 → 失败将校验错误回喂重试 2–3 次 → 仍失败降级/换 profile/报给任务层。
- **框架取舍**：Instructor（MIT，活跃）可替代手写重试循环，列为可选；Pydantic AI（MIT，v1 成熟，官方覆盖 Ollama/DeepSeek）功能超出薄适配层需要（agent/工具调用），**现在不引入**，待 Phase 6 Agent 需求明确时重新评估；Outlines 不需要（Ollama 已内置约束解码）。
- 边界约束：**适配层不知道任何业务实体**（只收 messages+schema），业务模块不得绕过适配层直连模型端点。

### 4.4 本地/云端分工建议

| 任务 | 建议 | 原因 |
| --- | --- | --- |
| Embedding/检索索引 | 本地 sentence-transformers（bge-m3） | 零成本、批量快、可取 sparse |
| 结构化字段提取 | 默认云端 DeepSeek（便宜+上下文够）；离线/敏感场景本地 qwen3:8b+json_schema | 云端无 16K 上下文瓶颈 |
| 带证据 QA | 本地检索 + 云端生成（或全本地） | 生成质量与成本平衡 |
| 综述长文 | 云端（128K） | 本地 16K 天花板 |
| 批量预处理 | 本地 | 零成本 |

---

## 5. 前后端与数据层选型

### 5.1 结论：延续既有技术栈，仅新增经过论证的组件

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 后端框架 | **FastAPI**（Python） | 已有实践；异步+Pydantic v2 原生；自动 OpenAPI 文档 |
| ORM/迁移 | **SQLAlchemy 2.0 + Alembic** | 已有实践 |
| 数据库 | **PostgreSQL 16/17 + pgvector**（Docker：`pgvector/pgvector:pg17`） | 见 §3.2 |
| 进程内任务 | **DB 队列表（ProcessingJob）+ 进程内 worker + 解析走进程池** | 单用户规模**不引入 Celery/Redis**——一个消息中间件的运维成本 > 收益；DB 队列天然可查可重试 |
| 前端 | **React + TypeScript + Vite + Ant Design** | AntD（MIT，当日级活跃）对中文数据密集 UI 适配最好；不换框架，理由见 5.2 |
| PDF 前端 | **react-pdf（PDF.js）**：TextLayer + customTextRenderer 实现证据高亮 | MIT，活跃；跨页高亮坐标换算需 POC（Phase 2 首个前端验证任务） |
| 表格 | **TanStack Table**（MIT，headless+虚拟化） | 对比矩阵与文献列表 |
| Markdown | **react-markdown**（+remark-gfm/remark-math） | AI 回答与笔记渲染 |
| 实时进度 | **SSE**（单向推送够用） | 比双向 WebSocket 简单一档 |

### 5.2 被否决的替代方案及理由（防止技术栈蔓延）

- **LangChain/LangGraph（Phase 1–5）**：本项目的模型用法是"结构化提取+受约束问答"，薄适配层+Pydantic 完全覆盖；引入 LangChain 会把证据链路埋进框架黑盒。Phase 6 Agent 需求明确后再评估 LangGraph 或 Pydantic AI。
- **独立向量库（Qdrant/Chroma）**：见 §3.2。
- **Celery+Redis 任务队列**：单用户无需分布式任务系统，DB 队列+进程池足够且可审计。
- **Streamlit 替代 React**：证据高亮跳转、比较矩阵、阅读器交互远超 Streamlit 表达力；Streamlit 保留在快速原型场景。
- **微服务拆分**：个人单机项目，模块化单体+import 约束即可（见 ARCHITECTURE §4）。
- **SQLite 替代 PostgreSQL**：pgvector 需求 + 已有 PG/Alembic 实践 + Docker 化部署习惯，直接 PG。

---

## 6. 开源项目与依赖复用调查（WP8）

### 6.1 项目评估表（许可证/活跃度均经 GitHub 核实，2026-11）

| 项目 | 许可证 | 活跃度 | 集成建议 | 关键理由 |
| --- | --- | --- | --- | --- |
| **PaperQA2**（Future-House/paper-qa） | Apache-2.0 | push 2026-10，release 2026.08 | **设计参考为主，可选依赖** | 其"搜索→证据收集→引用核验循环→带引用作答"是证据溯源 RAG 的最佳范本；但依赖重（LiteLLM/tantivy）且自带索引栈与本项目 PG 栈冲突，不宜直接嵌入 |
| **Zotero** | AGPL-3.0 | push 2026-11-07 | **仅经本地 API 交互（读），绝不复制代码** | AGPL 传染；本地 API（localhost:23119，镜像 Web API v3）可作未来可选集成 |
| **Zotero translation-server** | AGPL-3.0 | push 2026-11-06 | **可选 Docker sidecar** | 标识符→元数据转换，与主程序零代码耦合，规避 AGPL |
| Khoj | AGPL-3.0 | push 2026-08，2.0 长期 beta，**活动放缓** | 避开集成，仅设计参考 | AGPL+定位重叠+维护减速 |
| AnythingLLM | MIT | push 2026-11-07 | 仅设计参考（架构） | 借鉴 collector 与 server 分离拓扑、workspace 概念、来源引用展示 |
| Open WebUI | 自定义许可（BSD-3+品牌条款） | push 2026-11-07 | 仅设计参考（UI 交互），勿复制代码 | 品牌条款带来合规噪音；技术栈不同（Svelte） |
| paperless-ngx | GPL-3.0 | 活跃 | 避开（场景不匹配） | 通用扫描件 OCR 管理，无学术元数据/引用能力 |
| GPT Academic | GPL-3.0 | push 2026-01，**停滞约 9.5 个月** | 避开 | GPL+Gradio 形态+维护停滞；"整文翻译对照阅读"交互可参考 |
| gpt-researcher | Apache-2.0 | release v3.7.0（2026-09） | 设计参考 | 深度研究循环编排（规划→检索→验证→带引用报告），供综述功能参考 |
| Logseq / Obsidian | AGPL-3.0 / 闭源免费 | 活跃 | **Markdown 文件互操作，不集成** | 研究笔记落为本地标准 Markdown 目录（frontmatter+相对链接），双方 vault 直接指向，零耦合双写 |

### 6.2 前端组件（全部可直接作为 npm 依赖）

| 组件 | 许可证 | 用途 | 备注 |
| --- | --- | --- | --- |
| react-pdf / pdfjs-dist | MIT / Apache-2.0 | PDF 渲染+文本层证据高亮 | customTextRenderer 着色方案需 POC |
| TanStack Table | MIT | 文献列表（虚拟滚动）、对比矩阵 | headless，样式交 AntD |
| react-markdown | MIT | AI 回答/笔记渲染 | 配 remark-gfm、remark-math/rehype-katex |
| Ant Design | MIT | 基础 UI 组件库 | 中文生态最好 |

### 6.3 复用策略总结

1. **真正集成**：前端四件套；PG/pgvector；解析三层管线（§1.3）。可选 sidecar：GROBID、translation-server（均为容器边界交互）。
2. **只参考设计**：PaperQA2 的引用核验循环（本项目证据链的直接蓝本）、AnythingLLM 的服务拓扑、gpt-researcher 的综述编排、GPT Academic 的对照阅读交互。
3. **明确避开**：GPL/AGPL 代码级复用（Zotero/paperless-ngx/GPT Academic/Logseq/Khoj 源码）、Open WebUI 代码（品牌条款）、一切停滞项目。
4. ⚠️待确认项：Zotero 本地 API 写支持的起始版本；translation-server Docker 镜像 tag 策略；MinerU 许可证附加条件原文；Marker 的 JSON 锚定字段。

---

## 7. 最终推荐技术栈汇总

| 领域 | 推荐 | 备选（触发条件） |
| --- | --- | --- |
| 解析-锚点层 | PyMuPDF 2.x | — |
| 解析-结构层 | Docling（主）/ MinerU（中文对照，实测后定） | Marker |
| 解析-元数据层 | PDF 启发式 + Crossref/OpenAlex/arXiv | GROBID sidecar（Phase 2+） |
| 向量/检索 | PostgreSQL + pgvector + tsvector(RRF 融合) | Qdrant（百万块级/原生 BM25 需求时） |
| Embedding | bge-m3 via sentence-transformers（索引）/ Ollama（交互） | e5-large |
| Reranker | bge-reranker-v2-m3 via CrossEncoder（Phase 2 末可选） | — |
| 中文分词 | rjieba-py 应用侧分词 → tsvector | zhparser（Docker 合并镜像） |
| LLM 接入 | 自研薄适配层（OpenAI 兼容 + provider 配置 + Pydantic 校验重试） | Instructor（仅重试循环）；Pydantic AI（Phase 6 再评估） |
| 本地 LLM | qwen3:8b / qwen3:4b（q4），num_ctx 显式管理 | qwen2.5:7b |
| 云端 LLM | DeepSeek 主力；DashScope-Qwen 备选 | 未来 AI API Gateway |
| 后端 | FastAPI + SQLAlchemy 2.0 + Alembic + Pydantic v2 | — |
| 任务 | ProcessingJob 表 + 进程内 worker + 解析进程池；SSE 进度 | — |
| 前端 | React+TS+Vite+AntD+TanStack Table+react-pdf+react-markdown | — |
| 部署 | docker-compose：postgres（+可选 GROBID/translation-server sidecar）；后端/前端本机跑 | — |

**Python 版本策略**：项目 venv 优先锁定 **3.12/3.13**（torch/Docling 等重型依赖的 wheel 覆盖最稳）；PyMuPDF 已确认 3.13/3.14 可用。Phase 1 第一周做一次依赖解析演练，若全链 wheel 通过再考虑 3.14（验证任务见 ROADMAP Phase 1）。

**主要遗留待确认项汇总**（均已对应到 ROADMAP 验证任务）：Docling/MinerU 双栏实测表现；Marker 许可证权重条款细节；DeepSeek 当前模型命名；OpenAlex polite pool 新政细节；Zotero 本地 API 写版本；8GB 卡实测 tokens/s 与 KV cache 上限。
