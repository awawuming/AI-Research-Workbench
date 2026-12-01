# 0.3 更新与整体验收

本版本整合阅读卡片、引用追踪和双 AI 多论文工作区。整合 PR 直接以 main 为基线，包含此前两个 PR，无需依次合并。

## 更新

1. 切换到 `codex/research-workbench-release`，保留现有数据库和 `data/blobs`，更新前做好数据库与 PDF 备份。
2. 在原 Python 环境重新安装 `backend/requirements-dev.txt`，在 `frontend` 执行 `npm ci`。
3. Windows 使用 `scripts/start.bat`；脚本自动迁移，失败会停止并显示错误。手动启动则在后端执行 `python -m alembic upgrade head`。新增迁移为 `e73c19a24601`，包括分析历史与证据笔记，不删除旧论文。
4. 旧 embedding 索引需在论文详情重建；索引必须与当前本地 embedding 模型一致。没有 Docling 也能通过 PyMuPDF 阅读与检索；需要时额外安装 `backend/requirements-docling.txt`。

## 双 AI 配置

本地模型负责 embedding 与检索；原有本地问答折叠保留。新的远程分析独立配置，不要求本地大模型承担文章审阅。

在“模型设置”选择服务，填写模型和 API Key，保存后主动点击连接测试。默认关闭远程分析，不会自动付费调用。支持 Chat Completions、Responses、流式与非流式、自定义超时和可选环境代理。

| 服务 | API 根地址 | 后端环境变量（可选） |
| --- | --- | --- |
| DeepSeek | `https://api.deepseek.com` | `DEEPSEEK_API_KEY` |
| OpenCode Console | `https://opencode.ai/inference/openai/v1` | `OPENCODE_API_KEY` |
| OpenCode Go | `https://opencode.ai/inference/go/openai/v1` | `OPENCODE_API_KEY` |
| 自定义兼容服务 | 用户填写，HTTPS；本机接口可 HTTP | `ARW_ANALYSIS_API_KEY` |

模型名称请以服务实际可用列表为准。OpenCode Go 主要面向编码代理，请先确认套餐适用论文分析；按量接口可使用 Console。应用如实发送身份，不模拟编码代理。

参考：[DeepSeek 文档](https://api-docs.deepseek.com/)、[OpenCode Go](https://opencode.ai/docs/console/go/)、[OpenCode 接口适配](https://opencode.ai/docs/console/harnesses/)。

Key 保存在后端数据目录的 `private/analysis.json`，不返回浏览器、不存 localStorage、不进入导出。更换服务或地址会清除已存 Key；环境变量按服务读取。私密配置需自行妥善保管，现有备份脚本不保证包括此文件。远程分析会发送预览中的原文片段。

## 验收清单

| 场景 | 操作与预期 |
| --- | --- |
| 风格 | 列表、阅读器、模型设置保持 science 视觉；平板布局可阅读，无强制三栏挤压 |
| 选字 | 在 PDF 文字层选中句子，浮动工具栏可解释、提问、加笔记、复制；操作不清空选区 |
| 指针 | 切换选字与拖拽模式，拖拽只平移；文本仍可正常选择 |
| 定位 | 搜索正文、点击分析来源或证据，可跳到对应版本、页码及高亮位置 |
| 引用 | 点击编号或常见作者年份引用，查看参考文献；匹配库内论文，打开目标 PDF 并定位候选片段 |
| 歧义 | 同作者同年份或多个候选不擅自确认；无法识别时仍可检索与手动选择 |
| 多论文 | 打开第三篇论文并固定对照；切换文档及返回主论文，各自保留页码、缩放、滚动位置 |
| 证据夹 | 保存主论文和引用论文的原文、个人备注；刷新后可编辑、删除、定位及导出；并发修改提示冲突 |
| 阅读卡片 | 个人笔记与 AI 草稿分开；定位字段证据，未保存内容关闭时提示 |
| 分析 | 选择解释、提问、审阅或对比；预览发送来源，启动后流式输出，结束才显示已完成状态 |
| 停止与重试 | 停止生成，确认未把半成品显示为完成；失败有清晰提示，可重试 |
| 历史 | 查看历史，定位来源、导出 Markdown；相同配置与材料可使用已完成缓存 |
| 本地使用 | 不配置远程 Key 时，导入、阅读、卡片、笔记、本地 embedding 检索仍可使用 |

原文候选与模型分析均辅助阅读。编号校验只检查引用是否指向已提供的来源，不证明论断被充分支持。审阅使用有上限的跨章节片段；对比最多六篇，不等同于逐字审核全文。扫描 PDF、复杂双栏参考文献、跨行断句等仍可能需要人工查找；本版不承诺 OCR 全覆盖。取消会关闭本应用请求，供应商已发生的计费取决于其规则。

## 验证与复现

后端包括 PostgreSQL/pgvector 集成测试、迁移升降级、API Key 不回显、选区真实性、版本隔离、引用校验、分析缓存/取消/失败、证据并发修改和 Chat/Responses 传输。前端覆盖设置、分析状态、选区工具栏及阅读工作区。

常规检查：

```bash
# 后端需独立测试库，参见 scripts/run-tests.bat
cd backend
python -m pytest tests unit_tests -q
lint-imports
# 前端
cd ../frontend
npm test
npm run lint
npm run build
```

Linux 真实浏览器验收脚本（使用临时数据库、合成三篇论文、本地模拟 API，不碰个人数据库、不需要真实 Key）：

```bash
pip install -r backend/requirements-dev.txt -r backend/requirements-acceptance.txt
cd frontend
npm ci
npx playwright install --with-deps chromium
npm run build
cd ..
python scripts/browser_acceptance.py
```

可用 `ARW_BROWSER_EXECUTABLE` 指定已有 Chromium。脚本检查原生选字、保存笔记、引用定位、真实 HTTP/SSE 分析传输、三论文工作区与响应式布局。截图与日志写到忽略提交的 `.artifacts/browser`。自动化不调用付费服务；真实供应商连通性及模型分析质量需在用户配置 Key 后验收。

当前构建仍有较大 bundle 提示。Windows 启动流程保留并完善迁移失败提示，但本次自动化执行环境为 Linux，未声称完成 Windows 桌面实机验收。
