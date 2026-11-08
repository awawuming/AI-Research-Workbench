# P2 解析器状态：T2.1 选型实测（进行中）

- 日期：2026-11-07
- 结论：**Docling 适配层已集成，首测被模型下载阻塞，选型结论待定**

## 已完成

1. **双管线架构落地**：`parse` 任务支持 `pipeline` 参数（`pymupdf_fast` 默认 / `docling` 按需），
   两条管线产出同一 schema（sections/chunks/锚点），共享 `build_chunks` 分块器，
   解析版本链与证据体系完全兼容（DATA-MODEL §4.6）。
2. **PyMuPDF 快速层质量**：在 3 篇真实 arXiv 论文上 quality=high
   （含 2 篇双栏：左列→右列重排正确、References 定位正确）。
3. Docling 适配器：`app/adapters/parsers/docling_pipeline.py`
   （布局模型章节 + 页码 provenance + 共享分块）。

## 首测阻塞（诚实记录）

- Docling 首次运行需从 HuggingFace 下载布局模型（docling-layout-heron 等）。
- 走 hf-mirror 实测 25 分钟仅下载 164MB（ crawl 级速度），首测未跑到推理阶段即中止。
- 附带问题：即使模型就绪，CPU 推理一篇 15 页论文预计 5-15 分钟——
  实用化需要 GPU torch（RTX 5060 Blackwell 需 torch ≥2.7 cu128，约 2.5-3GB 下载）。

## 下一步（T2.1 收尾清单）

1. 模型获取：用 `hf download docling-project/docling-layout-heron`（支持断点续传）
   或用户手动下载（迅雷更快，用户记忆中确认）放入 `~/.cache/huggingface/hub`。
2. 安装 GPU torch（cu128）后重跑对比脚本（见下），在金标准集上输出
   双栏段落顺序正确率 / 章节边界 / 表格结构 / 中文论文四项对比。
3. 对比命令：

   ```bash
   HF_ENDPOINT=https://hf-mirror.com backend/.venv/Scripts/python.exe -c "
   from app.adapters.parsers import docling_pipeline
   r = docling_pipeline.parse_document(r'..\testdata\golden\arxiv_1506.02640.pdf')
   print(r['quality'], r['stats'])
   for s in r['sections']: print(s['level'], s['page_start'], s['title'][:40])"
   ```

4. 选型通过后：把 `PIPELINE` 默认值切到 `docling`（`app/modules/parsing/service.py`），
   旧 `pymupdf_fast` 版本保留为锚点层兜底。

## MinerU

尚未评估（其优势场景是中文论文）——等金标准集中的中文论文到位后一并实测。
