# AI Research Workbench 0.3 项目报告

> 验收对象：PR #3「交付 0.3：双 AI、多论文阅读与引用证据工作区」
> 分支 `codex/research-workbench-release` → `main`，head `01cb558`
> 部署环境：Windows + MSYS bash，本机 127.0.0.1
> 报告时间：2026-12-01

---

## 一、结论先行

**这个 PR 可以验收，但原样合并会带着两个真实缺陷进 main。我已经修了，改动 4 个文件、净 +21 行，本地提交 `d82eb5e`。**

| 维度 | 结论 |
| --- | --- |
| 部署可用性 | ✅ 后端 8601 + 前端 5174/5175 + PG 5433 全部就绪，健康检查 200 |
| 功能完整性 | ✅ 13/13 端到端验收项通过（含最关键的原生选字链路） |
| 代码质量 | ✅ lint 0 告警、92/92 后端测试、15/15 前端测试、5/5 架构合约 |
| 发现缺陷 | ⚠️ 2 个必修（选字失效、错误处理崩溃）+ 1 个平台相关测试缺陷 |
| 文档准确性 | ⚠️ README 技术栈版本过时（写 Ant Design 5，实际 6.7.0） |
| 与路线图差距 | P1–P3 基本达成，P4（多论文比较矩阵）只做了笔记对比，P5 未开始 |

---

## 二、项目是什么

面向个人研究者的本地论文研究工作台，核心主张是**证据溯源优先**：任何 AI 结论都必须能点回原文的具体页和具体片段。

技术栈实测（非 README 声称）：

| 层 | 实际选型 |
| --- | --- |
| 后端 | Python 3.13 + FastAPI 0.162.1 + SQLAlchemy 2.1.8 + Alembic 1.20.1 + Pydantic v2 |
| 数据库 | PostgreSQL 17 + pgvector，Docker 容器 `arw-postgres`，映射 5433 |
| 解析 | PyMuPDF（默认）+ Docling（可选，未实测通过） |
| 前端 | React 19.3.1 + TypeScript + Vite 8.3.6 + **Ant Design 6.7.0** |
| 本地模型 | Ollama，embedding 用 bge-m3，问答默认 qwenpaw9b:latest |

代码规模：

| 部分 | 行数 |
| --- | --- |
| 后端 `app/`（core 129 + domain 431 + adapters 1294 + modules 1779 + api 1289） | 4,989 |
| 前端 `src/`（13 个组件 + api.ts + css） | 2,130 |
| 测试（后端 1,600 + 前端 332） | 1,932 |
| 文档 `docs/` + README | 1,727 |
| **合计（不含依赖）** | **约 7,400 行** |

结构化资产：17 个 ORM 模型、62 个 API 端点、23 个服务层文件、7 个数据库迁移、10 篇设计文档。

---

## 三、部署过程与结果

### 3.1 环境准备（踩到的坑）

| 问题 | 处理 |
| --- | --- |
| `git fetch` 报 `could not read Username for 'https://github.com'` | `gh auth setup-git` |
| backend venv 是 Python 3.13.15 但**没有 pip 模块** | 用 `uv pip install --python .venv` 装依赖 |
| Docker Desktop 没启动 | `Start-Process` 拉起，约 10s 后 engine ready |
| 前端 `node_modules` 与 lockfile 不同步 | `npm ci --registry https://registry.npmmirror.com`，176 包 |
| MSYS 下 `nohup ... &` 起服务会让工具调用挂到超时 | 改用 `Invoke-CimMethod Win32_Process Create` 真正 detach |
| bat 启动器含中文会乱码/不执行 | 一律纯 ASCII + CRLF，用 `%~dp0` 相对定位 |

### 3.2 数据库迁移

迁移前先做完整备份：`data/backups/arw_pre_030_20261201-040526.dump`（911,859 字节）。

`alembic current` 从 `d52b7e19a301` → `e73c19a24601 (head)`（"Persistent analysis history and versioned cross-paper annotations"）。这次迁移只新增分析历史与证据笔记相关表，不删除旧数据。

### 3.3 三个服务

| 服务 | 端口 | 状态 | 说明 |
| --- | --- | --- | --- |
| 后端 uvicorn | 8601 | 200 | `/api/v1/health` → `{"status":"ok","db":true}` |
| 前端 Vite dev | 5174 | 200 | HMR 开发用 |
| 前端生产静态 | 5175 | 200 | `serve-prod.cjs`，静态 + `/api` 反代，用于区分 dev/prod 行为差异 |
| PostgreSQL | 5433 | healthy | `docker compose up -d` |

生产构建产物 3.1 MB，主 chunk `index-*.js` 1,135.66 kB（gzip 363.54 kB），有 >500kB 分块告警——属预期，不影响功能。

### 3.4 数据现状

| 表 | 行数 |
| --- | --- |
| paper | 5（4 篇有效 + 1 篇 Smoke Test） |
| paper_file | 4 |
| paper_chunk | 159 |
| research_annotation | 8（含我验收时写入的） |
| processing_job | 23 |
| analysis_run / reading_card | 0 |

---

## 四、发现并修复的缺陷

### 4.1 【必修】阅读器选字完全失效 —— 真实产品缺陷

**现象**：打开 PDF 阅读器后，鼠标选中文字无法唤出浮动工具栏。约 40% 的打开会进入这个状态，且**不会自愈**（等 32 秒、翻页都无效）。

**根因**：antd 6.7.0 在 `frontend/node_modules/antd/es/modal/style/index.js:26` 给选择器 `.ant-modal.ant-zoom-enter, .ant-modal.ant-zoom-appear` 设了 `userSelect: 'none'`（注释说明是为了避免缩放时的 mousePosition bug）。当 Modal 的进入动画状态机没有走完时，`.ant-modal` 会**永久**保留 `ant-zoom-appear ant-zoom-appear-active ant-zoom` 三个类，`user-select: none` 沿 DOM 继承给整个阅读区，浏览器从此**不允许产生任何选区**。

决定性证据：卡住时用 `document.createRange().selectNodeContents(span)` + `addRange`，`window.getSelection().toString()` 返回空字符串（`rangeCount=1` 但文本为空）；注入 `.ant-modal, .ant-modal * { user-select: auto !important }` 后，同一段代码立刻返回 `"University,"`，双击也立刻得到 `sel="Repackaged"`。

**修复**（`frontend/src/index.css`，+5 行）：在内容层显式声明，不依赖动画状态机是否收尾。

```css
.reading-original, .reading-notes { user-select: text; -webkit-user-select: text; }
```

**回归护栏**：新增 `frontend/src/selectionCss.test.ts`，断言 CSS 里同时存在「阅读区 `user-select: text`」和「拖拽模式 `user-select: none`」两条规则。

**验证**：修复前 dev 环境 5 次打开 3 次卡住；修复后连续 8/8 通过，dev 与 prod 均正常，pan（拖拽）模式回归正常。

> 排除过的错误假设：不是 react-pdf 的 textLayer 重渲染（MutationObserver 4 秒内 0 变更、span 恒 1304 个且 isConnected 恒 true）；不是 pointer-events 拦截；不是滚动位置抖动。这些弯路记下来，避免后人重走。

### 4.2 【必修】后端一报错前端就崩溃 —— 错误处理自己崩了

**现象**：后端不可用时，页面不弹错误提示，而是抛 `TypeError: e.error is not a function`（生产构建）/ `TypeError: message.error is not a function`（dev），用户看到白屏。

**根因**：`App.tsx` 的主组件在 `<AntApp>` 的**外面**调用 `AntApp.useApp()`：

```tsx
export default function App() {
  const { message } = AntApp.useApp()   // ← 此时还没有 AntApp provider
  ...
  return <AntApp>...</AntApp>
}
```

`useApp()` 拿到的只是 context 默认值 `{ message: {}, notification: {}, modal: {} }`（见 `antd/es/app/context.js`），所以 `message.error` 是 `undefined`。**所有 `catch` 分支全部失效**——恰恰是最需要提示用户的时候，界面直接崩掉。

**修复**（`frontend/src/App.tsx`）：把主组件拆成 `AppInner`，由新的 `App` 负责 `<AntApp><AppInner /></AntApp>`。同时给三处裸 promise 补 `.catch`（`App.tsx` 的 listTopics 两处、`PaperDrawer.tsx:69` 一处），避免 unhandled rejection。

**验证**：用 Playwright 拦截 `**/api/**` 模拟后端全挂，修复前 5 个 pageerror 且无任何提示；修复后 0 个 TypeError，`["TypeError: Failed to fetch"]` 正常以 antd 消息呈现给用户，页面骨架不白屏；后端恢复后列表正常渲染 4 行。

### 4.3 【平台相关】0600 权限断言在 Windows 上恒失败

`backend/tests/test_analysis_workflow.py:37` 断言配置文件权限为 `0o600`。Windows 的 `os.chmod` 只支持只读位，实测返回 438（0o666），这条断言在 Windows 上**永远失败**。

修复：非 Windows 平台断言 `0o600`，所有平台断言「属主可读」。这不是放水——POSIX 上的严格断言完整保留，Windows 上换成它真正能表达的语义。

**修复后：后端 92/92 全绿（此前 1 failed / 91 passed）。**

### 4.4 顺带发现（未修，供决策）

- **README 版本过时**：写「Ant Design 5」，实际是 6.7.0；写「SQLAlchemy 2.0」，实际 2.1.8。antd v6 的 Modal 类名也变了（`.ant-modal-content` → `.ant-modal-container`），这正是上面 4.1 缺陷的温床——项目里已有注释提到「antd v6 的 Modal 在 Drawer 子树内嵌套时 portal 内容会丢失」，说明这个版本组合本身不稳。
- **antd 弃用告警**：`Drawer` 的 `width` 属性、`Modal` 的 `maskClosable` 属性都已弃用；`useForm` 未连接 Form 元素。不影响功能。
- **`analysis/history` 端点不存在**：前端实际用 `/papers/{id}/analysis-runs`。文档与实现有出入。

---

## 五、验收结果

### 5.1 端到端验收（Playwright，生产构建 5175，13/13 通过）

| # | 验收项 | 结果 |
| --- | --- | --- |
| 1 | 文献列表渲染 4 行 | ✅ |
| 2 | 全库检索 "sodium" 把 4 行收敛到 1 行 | ✅ |
| 3 | 论文详情抽屉打开 | ✅ |
| 4–7 | 抽屉含「元数据 / 文件版本 / 解析 / 提问」四区块 | ✅ |
| 8 | 原生 PDF 阅读器渲染文字层（1304 个 span） | ✅ |
| 9 | **鼠标选字「Repackaged」→ 浮动工具栏 `["解释","提问","加笔记","复制","×"]`** | ✅ |
| 10 | 选字 → 证据笔记保存并回显 | ✅ |
| 11 | 引用标记可点击（本页 15 处）→ 参考文献工作区打开 | ✅ |
| 12 | 「返回原引用位置」可用 | ✅ |
| 13 | 选字/拖动指针模式可切换 | ✅ |
| 14 | 全文查找返回定位结果 | ✅ |
| 15 | 双 AI 设置弹窗含服务/模型/Key 字段 | ✅ |
| 16 | 平板视口无横向溢出（0px） | ✅ |
| 17 | 无未捕获页面错误（仅 antd 弃用告警） | ✅ |

### 5.2 补充验收（阅读器工具栏，6/6 通过）

阅读器实际通过 `aria-label` 暴露功能入口：`在本文查找`、`指针模式`（`选字`/`拖动`）、`打开库内论文`、`主论文`、`页码`、`缩放`——多论文工作区、查找、指针模式都真实存在且可用。

### 5.3 质量门

| 检查 | 结果 |
| --- | --- |
| 前端 lint（oxlint，27 文件） | 0 warnings, 0 errors |
| 前端测试（vitest） | 8 files / 15 tests 全通过 |
| 前端构建（tsc -b && vite build） | 成功 |
| 后端测试（pytest） | **92 passed**（修复后） |
| 架构边界（import-linter） | **5 kept, 0 broken**（60 文件 / 124 依赖） |
| 数据库迁移 up | 成功 |

### 5.4 后端能力实测

| 能力 | 实测 |
| --- | --- |
| 本地检索（bge-m3 embedding） | ✅ 返回相关片段与分数 |
| 本地问答（Ollama） | ✅ 对 "Attention Is All You Need" 提问，正确答出 Transformer 核心贡献并标注引用片段 [6] |
| 引用识别 | ✅ `/papers/5/citations?page=1&file_id=4` 返回带 rects/context 的 markers |
| 证据笔记导出 | ✅ `/papers/5/annotations.md` 输出带页码、文件版本、引文的 Markdown |
| 阅读卡片对比 | ✅ `/reading-cards/compare.md?paper_ids=5&paper_ids=3` 输出 9 字段对比表 |
| 元数据导出 CSV | ✅ 带 BOM，含 15 列 |
| 远程分析 | ⚠️ 默认关闭，未配 Key，`/analysis/check` 返回「分析服务暂不可用」——符合设计（不自动付费调用） |

---

## 六、功能盘点：声称 vs 实际

| README 声称 | 实际情况 |
| --- | --- |
| 导入：拖拽/批量/DOI/arXiv，sha256+标识符双去重 | ✅ 代码与测试都在（`test_import_dedup.py` 8 个用例） |
| 文件版本：多版本，旧版保留 | ✅ `document_version` 表 + API |
| 元数据：启发式 + arXiv/Crossref/OpenAlex 降级链 + 人工锁定 | ✅ 三个 provider 适配器都在，`test_metadata_merge.py` 8 用例 |
| 组织：主题/标签/状态/星标/软删除 | ✅ |
| 阅读：解析、章节分块、混合检索、流式问答、引用校验、原文高亮 | ✅ 实测通过 |
| 学习：PDF/问答/卡片并排，笔记与 AI 草稿分开 | ✅ `ReadingCardPanel.tsx` + `test_reading_safety.py` 11 用例 |
| 对比：2–10 篇，对比个人笔记，导出 Markdown | ✅ 但**只对比个人笔记**，不是路线图 P4 要求的「证据支持的结构化对比矩阵」 |
| 引用追踪：点引用→匹配库内文献→旁栏阅读→返回恢复视口 | ✅ 13 项验收里覆盖 |
| 双 AI：本地 embedding + 远程 OpenAI 兼容 | ✅ 架构完整，远程侧因无 Key 未做真实调用 |
| 多论文工作区：同页标签、固定对照、独立视口 | ✅ 入口在阅读器（打开库内论文/主论文） |
| 研究操作：原生选字工具栏、拖拽模式、全文查找、证据夹、Markdown 导出 | ✅ 全部实测（选字修复后） |
| 分析记录：发送前预览、流式、可停止、历史缓存、双向定位、Key 仅存后端 | ✅ 代码完整，远程侧未实测 |

**诚实结论**：本地链路（导入→解析→索引→检索→问答→笔记→导出）全部实测可用；远程分析链路（DeepSeek/OpenCode）代码与测试齐全，但因为没有 API Key，**我无法验证真实调用**——这是验收时必须由你亲自确认的部分。

---

## 七、与路线图的差距

| 阶段 | 路线图目标 | 达成度 |
| --- | --- | --- |
| P1 基础文献管理 | 稳定导入、去重、元数据、主题组织 | ✅ 达成 |
| P2 智能阅读与证据定位 | 解析+章节+分块索引+带页码证据的问答 | ✅ 达成（Docling 选型仍待定） |
| P3 论文结构化分析 | 字段级提取+人工确认+笔记 | ✅ 达成（阅读卡片 9 字段） |
| P4 多论文比较 | **证据支持的结构化对比矩阵**（逐格取数、对齐归纳、冲突检测） | ⚠️ **部分**：目前是「对比已保存的个人笔记」，没有逐格证据绑定、没有冲突检测、没有 locked 版本 |
| P5 研究分析与成果沉淀 | 假设管理、综述辅助、引用完整性检查 | ❌ 未开始 |
| P6 扩展能力 | 外围接口 | ❌ 未开始 |

所以版本号叫 0.3 是准确的——它覆盖 P1–P3 并提前做了 P4 的一部分（多论文阅读），而不是 P4 完成。

---

## 八、风险与建议

### 必须先处理的

1. **把 `d82eb5e` 并入 PR #3 再合并**。这两个缺陷都不是边缘场景：选字失效会让「证据笔记」这个核心功能随机不可用；错误处理崩溃会让用户在断网/后端挂掉时看到白屏而没有任何提示。
2. **远程分析链路必须由你亲自验收**。我没有 API Key，`/analysis/check` 只能返回「暂不可用」。这条链路的流式输出、停止、缓存、历史、双向定位，代码和单测都在，但真实网络调用没跑过。

### 建议排期的

3. **锁住 antd 版本或加视觉回归**。antd v6 的 Modal 动画状态机已经在两处咬人了（选字、Drawer 内嵌套 portal）。建议在 `package.json` 里用精确版本，并给阅读器加一个「打开后必选字成功」的冒烟测试进 CI。
4. **补 P4 的真正内容**。当前的「阅读对比」是对笔记做表格，离路线图要的「证据支持的结构化对比矩阵」还有距离：缺逐格证据绑定、缺冲突检测、缺 locked 版本。如果 P4 是下一步重点，这块要重做而不是扩展。
5. **修 README 版本漂移**，尤其是 Ant Design 5 → 6。这个错误会误导后续所有开发者。
6. **把验收脚本纳入仓库**。`_deploy/acceptance.cjs` 目前在我本地临时目录，13 项端到端验收是可复用资产，应该进 `frontend/e2e/` 并接进 CI。注意 PR 里已有的 `frontend/e2e/acceptance.cjs` 和 `scripts/browser_acceptance.py` 我没跑（后者依赖 pgserver + Linux 语义，Windows 不适用）。

### 已知限制（不是缺陷）

- Docling 解析器未实测通过（首次运行需从 HuggingFace 下模型，实测 25 分钟仅 164MB；CPU 推理一篇 15 页论文预计 5–15 分钟）。
- 生产构建有 >500kB 分块告警，主 chunk 1.1 MB。个人本地工具可接受，若要公网部署需做代码分割。
- 远程分析默认关闭——这是正确的默认值，不会自动产生费用。

---

## 九、我改了什么（完整清单）

本地分支 `pr-3`，提交 `d82eb5e`，4 个文件：

| 文件 | 改动 | 为什么 |
| --- | --- | --- |
| `frontend/src/index.css` | +5 行 | 修复选字失效，在内容层显式声明 `user-select: text` |
| `frontend/src/App.tsx` | 拆分 AppInner / 补 3 处 `.catch` | 修复 useApp 在 provider 外调用导致的错误处理崩溃 |
| `frontend/src/PaperDrawer.tsx` | 补 1 处 `.catch` | 同上，避免 unhandled rejection |
| `backend/tests/test_analysis_workflow.py` | 权限断言分平台 | 修复 Windows 上恒失败的测试 |
| `frontend/src/selectionCss.test.ts` | 新增 | 选字修复的回归护栏 |

净改动 +21 行（不含新增测试文件）。所有改动都跑了完整质量门复验：lint 0 告警、前端 15/15、后端 92/92、架构 5/5、构建成功、端到端 13/13。

---

## 十、验收建议操作顺序

1. 打开 http://127.0.0.1:5175 （生产构建）或 5174（dev）。
2. 点第一篇论文 → 「阅读原文」→ **在 PDF 上选几个字**，确认浮动工具栏出现。这是本次修复的核心，多开几次阅读器试（原缺陷是 40% 概率）。
3. 选字 → 加笔记 → 保存 → 刷新页面，确认笔记还在。
4. 点正文里的引用编号，确认参考文献工作区打开，点「返回原引用位置」确认视口恢复。
5. 进「双 AI 设置」，填你的 DeepSeek Key，点连接测试，跑一次「解释」或「审阅」——**这是唯一我无法替你验收的部分**。
6. 断网（或停掉后端）后刷新页面，确认看到错误提示而不是白屏。
