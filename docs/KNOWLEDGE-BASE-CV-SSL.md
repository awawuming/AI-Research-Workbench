# CV / 自监督初始知识库（2026-12-02）

本次把一批 ViT 与自监督学习论文导入工作台，并建立初级分类。工作台仍是**存储与标注层**；`~/.claude/skills` 里的技能是**流程层**，两者通过本文档描述的接口衔接。

## 1. 入库结果

- 目标论文 14 篇，成功入库 **13 篇**；1 篇讲义链接失效，未导入。
- 工作台现有 4 篇旧论文不受影响；本次新增论文 ID 为 6–16、19、20。
- 4 个研究主题、25+ 标签；论文可同时属于多个主题。

| ID | 论文 | arXiv / DOI | 主题 | 标签（节选） |
|---|---|---|---|---|
| 6 | Training data-efficient image transformers & distillation through attention (DeiT) | 2012.12877 | ViT 架构 | distillation-token, teacher-student, data-efficient |
| 7 | An Image is Worth 16x16 Words (ViT) | 2010.11929 | ViT 架构 | vision-transformer, image-patches, pretraining |
| 8 | Swin Transformer | 2103.14030 | ViT 架构 | shifted-window, hierarchical, attention |
| 9 | Emerging Properties in Self-Supervised Vision Transformers (DINO) | 2104.14294 | 自监督学习 | self-distillation, momentum-teacher, centering, collapse |
| 10 | DINOv2 | 2304.07193 | 自监督学习；视觉基础模型与多模态 | koleo, distillation, foundation-model |
| 11 | SimCLR | 2002.05709 | 自监督学习 | contrastive, augmentation |
| 12 | MoCo | 1911.05722 | 自监督学习 | contrastive, momentum-encoder, queue |
| 13 | BEiT | 2106.08254 | 自监督学习 | masked-image-modeling, bert, tokenizer |
| 14 | MAE | 2111.06377 | 自监督学习 | masked-autoencoder, reconstruction |
| 15 | CLIP | 2103.00020 | 视觉基础模型与多模态 | vision-language, contrastive, zero-shot |
| 16 | Segment Anything | 2304.02643 | 视觉基础模型与多模态 | segmentation, promptable, foundation-model |
| 20 | Connecting the Dots in Self-Supervised Learning | DOI 10.1007/s11390-022-2158-x | 自监督学习；综述与教材 | survey, self-supervised, beginner |
| 19 | A Survey on Self-Supervised Representation Learning | 2308.11455 | 自监督学习；综述与教材 | survey, self-supervised |

### 未导入

- **Self-supervised and Representation Learning（UMD CMSC426 讲义）**：原始链接、http 版本与 Wayback CDX 均返回 404，没有可用副本。

### 清单纠错

清单里有两处 arXiv ID 指向了别的论文：

1. `A Survey on Self-Supervised Representation Learning` 写成 **2308.11483**，该 ID 实际是 LLM 论文 *Large Language Models Sensitivity to The Order of Options in Multiple-Choice Questions*。已软删除 paper 17，按正确 ID **2308.11455** 重新导入为 paper 19，错误 PDF 归档到 `rejected/`。
2. `Connecting the Dots in Self-Supervised Learning` 写成 **2201.09713**，该 ID 实际是数学论文 *A Boundary Value Problem for ... Parabolic-Hyperbolic Equations*。该综述没有 arXiv 版可核验；已软删除 paper 18，按 Springer 开放获取版 DOI **10.1007/s11390-022-2158-x** 重新导入为 paper 20，错误 PDF 归档到 `rejected/`。

## 2. 数据来源与校验

- PDF 用 HTTP Range 分块（400 KiB/块）下载，逐块校验 `Content-Range`，最终校验总字节数、`%PDF` 头与页数，避开本机代理对大响应的静默截断。
- 入库走工作台原生接口：`POST /papers/import-identifier` → `POST /papers/{id}/versions`；sha256 去重，原始 PDF 进入 `data/blobs/`。
- 归档：`data/import-staging/2026-12-02-cv-ssl/` 保留 PDF、`manifest.json`、`import-report.json`、`metadata-fix-report.json`、`corrections.json`，用于审计与重导。

### 元数据修正说明

自动元数据链在本机遇到两个问题：

1. **arXiv API 返回 403**，已知 arXiv ID 无法从 arXiv 查询。
2. PDF 启发式把首页的 `arXiv:xxxx.xxxxx [cs.CV] 日期` 页眉当成了标题，导致后续标题检索失配，曾把两篇综述挂成完全不相关的论文。
3. OpenAlex 对 `10.48550/arXiv.*` 的 DOI 查询返回了不相关记录（2308.11483、2201.09713 均可复现），不能作为权威回退。

因此本次采用：

- 标题、年份、会议/期刊：以用户提供的清单为准（人工整理），两处错误 ID 按正确论文修正。
- 作者、摘要：OpenAlex 标题检索，要求归一化标题**完全一致**；两篇修正论文按正确 DOI 从 OpenAlex 取作者/摘要。
- 因走的是人工修正接口，界面里这些字段的 provenance 显示为 `manual`；真实来源记录在 `corrections.json`。

## 3. Skills 与工作台的衔接

| Skill | 工作台对应位置 | 用法 |
|---|---|---|
| `paper-evidence-extraction` | 阅读卡片（`ReadingCard.evidence` / `notes`） | 先在工作台精读并标注，再让 skill 输出带页码/表号的证据卡；证据卡 JSON 可粘贴到阅读卡片 |
| `cross-paper-comparison` | 对比面板 / Markdown 导出 | 用多篇论文的证据卡做对照表，明确数据、分辨率、预训练、预算是否可比 |
| `reproduction-audit` | 分析记录（`AnalysisRun`）/ 笔记 | 把论文、代码 commit、配置、日志交给 skill 审计；结论写回论文笔记 |

这三个技能已安装在用户级 `~/.claude/skills/`（Windows: `%USERPROFILE%\.claude\skills\`），在本项目中直接可用；它们只定义流程，不提供后台调度、多智能体或 GPU 执行。

示例触发：

- “对 paper 7 做证据卡，标清页码和表号。”
- “比较 paper 7、9、10 的预训练数据与训练预算是否可比。”
- “按 reproduction-audit 审计 paper 10 的复现日志。”

## 4. 本次修复与剩余建议（2026-12-02）

已修复：

1. **PDF 标题启发式**：`backend/app/adapters/parsers/pymupdf_adapter.py` 的 `extract_heuristic_title` 改为按行处理，跳过旋转的 arXiv 侧边印章、水平 arXiv/DOI/页码样板行，重建多行标题并归一化连字（`ﬁ`→`fi` 等）。真实 13 篇 PDF 的标题提取 13/13 命中。
2. **标题降级链**：`backend/app/modules/metadata/service.py` 只接受归一化后**完全一致**的标题，不再用 0.75 的模糊相似度。ViT 能命中官方记录，同时会拒绝 *Not All Images are Worth 16x16 Words*、*Survey on SSL Using Image Transformations* 等相似标题。
3. **OpenAlex DOI 校验**：`backend/app/adapters/metadata_providers/openalex.py` 在返回记录的 DOI 与请求不一致时返回 `None`，避免把别篇论文的引用数写进来。
4. **引用数查询参数**：`fetch_citation_count` 之前把 `mailto=None` 传给 `httpx.Client.request`，每次都会抛 `TypeError` 被静默吞掉，引用数长期为空。已移除该关键字；真实查询 `10.1038/nature14539` 现在返回 112525。

测试：`pytest tests unit_tests` → **100 passed**；新增标题启发式、标题严格匹配、OpenAlex DOI 校验与 `mailto` 回归测试。

剩余建议：

1. **批量导入**：现有 API 需逐篇 identifier + 上传，没有批量入口。可增加 `scripts/import-manifest.py`（读 `manifest.json`，幂等调用上述接口），本次使用的外部脚本未提交。
2. **全文索引**：本次导入触发的 index 任务出现 503（embedding 服务不可用）；入库与元数据不受影响，但全文检索/问答需要先在“模型设置”里配置可用的 embedding 服务。
3. **历史重复**：库内 paper 2/3 的 arXiv 1706.03762 重复触发过 unique 约束，属导入前既有数据，本次未处理。

## 5. 复现导入顺序

1. `POST /api/v1/papers/import-identifier`，body `{"identifier":"arXiv:<id>" 或 "10.xxxx/..."}`，拿 `paper_id`；
2. `POST /api/v1/papers/{paper_id}/versions`，multipart 上传 PDF；
3. 等待 metadata 任务，或核对标题后用 `PATCH /api/v1/papers/{paper_id}/metadata` 人工修正；
4. `POST /api/v1/topics` 建主题，`POST /api/v1/topics/{topic_id}/papers` 挂论文；
5. `POST /api/v1/papers/{paper_id}/tags`，body `{"names":[...]}`。

## 6. 验证记录

- 13/13 目标论文在库，标题、作者数、摘要长度均非空。
- 主题计数：ViT 架构 3；自监督学习 8；视觉基础模型与多模态 3；综述与教材 2。
- paper 17 / 18 已软删除；paper 19、20 为正确综述；两篇错误 PDF 已归档到 `rejected/`。
- PDF 校验：paper 19 为 2,237,936 字节 / 48 页；paper 20 为 770,781 字节 / 20 页（与 Content-Length 一致）。
- 标题启发式：13 篇真实 PDF 全部提取出正确标题。
- 元数据链路：ViT 的 OpenAlex 记录通过严格匹配；相似标题 *Not All Images are Worth 16x16 Words* 与三篇相似综述均被拒绝。
- 引用数：错误 arXiv DOI 返回 `None`；`10.1038/nature14539` 返回 112525。
- 后端测试：`pytest tests unit_tests` → 100 passed。
