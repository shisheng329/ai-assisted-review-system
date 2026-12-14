# AI 驱动文献筛选与分析系统

一个基于 `Streamlit + SQLite` 的文献筛选与分析 SaaS Demo。系统支持多用户、多项目、题录数据导入、AI 辅助筛选、BERTopic 聚类分析、PDF 结构化提取和结果导出，适合范围综述、系统综述、证据图谱和课题组内部测试使用。

## 项目功能

- 用户注册、登录和个人 API 配置。
- 多项目管理。
- CSV/XLSX/XLS 题录数据导入。
- 多数据文件管理和当前数据源切换。
- AI 辅助文献预筛选与题名摘要阶段的人机协同审核。
- Prompt 草稿、AI 扩写、双语审阅和版本历史。
- BERTopic 聚类分析。
- 主题命名、主题解释和图表解读。
- 基于模板的 PDF 信息提取。
- 筛选、聚类和 PDF 提取结果导出。
- 本地、Docker、云服务器和 Streamlit Community Cloud 测试部署支持。

## 技术栈

- 应用框架：Streamlit。
- 数据库：SQLite。
- 数据处理：Pandas、openpyxl、xlrd。
- 大模型调用：httpx。
- 可视化：Plotly。
- 聚类分析：BERTopic、UMAP、SentenceTransformers、scikit-learn。
- PDF 解析：pypdf。
- 部署：Python venv、Docker Compose、Nginx、systemd、Streamlit Community Cloud。

## 本地运行

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app/main.py --server.port 8502
```

访问：

```text
http://localhost:8502
```

本地默认运行数据目录：

```text
data/
uploads/
exports/
```

这些目录已被 `.gitignore` 排除，不应提交到 GitHub。

## V1 稳定版与 V2 人机协同版

### V1 稳定基线

V1 冻结在分支 `release/v1-stable` 和标签 `v1-stable-before-human-review`，继续使用原有运行目录与端口：

```powershell
git switch release/v1-stable
streamlit run app/main.py --server.port 8502
```

V1 使用 `data/`、`uploads/`、`exports/`。不要在 V1 分支运行 V2 数据迁移。

### V2 人机协同开发版

V2 位于 `feature/v2-human-review`，题名摘要阶段新增：

- AI 预筛选；
- 批次完成前隐藏 AI 信息的人工盲态审核；
- AI—人工一致、硬冲突和软冲突对比；
- 不可覆盖的分歧裁决；
- 确定性计算的题名摘要最终结果；
- 最终结果与完整审计记录独立导出；
- BERTopic 从最终结果、AI 预筛选结果或独立数据集取数。

V2 使用独立数据库、文件目录和端口。PowerShell 启动示例：

```powershell
git switch feature/v2-human-review
$env:APP_EDITION='v2'
$env:DATABASE_PATH='data-v2/app-v2.db'
$env:UPLOADS_PATH='uploads-v2'
$env:EXPORTS_PATH='exports-v2'
streamlit run app/main.py --server.port 8504
```

访问 `http://localhost:8504`。可复制 `deploy/v2.env.example` 作为部署环境变量参考。

### 将 V1 数据复制到 V2

迁移命令始终创建新的 V2 数据库，不会在 V1 数据库上原地迁移；源和目标相同时会拒绝执行：

```powershell
python scripts/migrate_v1_to_v2.py `
  --source-db data/app.db `
  --target-db data-v2/app-v2.db `
  --source-uploads uploads `
  --target-uploads uploads-v2 `
  --source-exports exports `
  --target-exports exports-v2
```

目标数据库或目标目录已经存在时，命令会停止，避免覆盖已有 V2 数据。迁移在复制后的 V2 数据库内以事务方式执行且可重复检查。

### 独立部署与回退

V1 和 V2 必须使用不同端口及独立 `DATABASE_PATH/UPLOADS_PATH/EXPORTS_PATH`。部署 V2 时不要复用 V1 的持久化卷。

需要回到 V1 代码时：

```powershell
git switch release/v1-stable
# 或从稳定标签创建恢复分支
git switch -c restore-v1 v1-stable-before-human-review
```

代码回退不会自动删除或覆盖任何 V2 运行数据。

## Docker 运行（可选）

Docker 方式保留为本地或兼容环境测试方案。

```powershell
docker compose build --no-cache
docker compose up -d
```

访问：

```text
http://localhost:8503
```

健康检查：

```text
http://localhost:8503/health
```

## 在线部署

### 云服务器非 Docker 部署

推荐的正式测试架构：

```text
GitHub 仓库 -> 云服务器 git pull -> Python venv -> systemd -> Nginx -> HTTP/HTTPS
```

部署文档：

- `deploy/README.md`
- `deploy/ALIYUN_39.105.174.183.md`

推荐服务器数据目录：

```text
/opt/literature-screening-data/app.db
/opt/literature-screening-data/uploads
/opt/literature-screening-data/exports
```

对应环境变量：

```env
DATABASE_PATH=/opt/literature-screening-data/app.db
UPLOADS_PATH=/opt/literature-screening-data/uploads
EXPORTS_PATH=/opt/literature-screening-data/exports
```

### Streamlit Community Cloud 测试部署

Streamlit Community Cloud 适合快速测试和演示，不适合作为正式长期数据平台。详细说明见：

```text
deploy/STREAMLIT_CLOUD.md
```

部署参数：

```text
Branch: main
Main file path: app/main.py
Python version: 3.11
```

## 项目目录结构

```text
app/
  main.py                 # Streamlit 入口、登录态、导航和页面 shell
  ui.py                   # UI 辅助函数和全局样式
  i18n/messages.py        # 中英文界面文案
  modules/                # 项目、资料、仪表盘、数据接入、筛选、聚类、PDF 页面
  services/               # 数据库、认证、存储、LLM、筛选、BERTopic、PDF 服务
deploy/                   # 部署文档、systemd、Nginx、脚本
plans/                    # 目标系统手册和历史修复计划
data/                     # 本地数据库，忽略提交
uploads/                  # 本地上传文件，忽略提交
exports/                  # 本地导出文件，忽略提交
```

## 核心功能说明

### 数据接入

项目内可上传多个题录数据文件，并指定当前数据源。题录文件至少需要包含 `Record-id`、`Title`、`Abstract`。

### 文献筛选

用户填写结构化综述配置、纳入与排除标准和筛选维度。系统支持 AI 扩写、最终 Prompt 组装、双语对照、Prompt 版本保存和 AI 预筛选。V2 在此基础上提供盲态人工审核、人机对比、冲突裁决、题名摘要最终结果及完整审计导出。

### BERTopic 聚类

V2 聚类分析可使用题名摘要最终结果、仅 AI 预筛选结果或独立上传的数据集。最终结果和 AI 预筛选来源会明确标注分析边界，独立上传文件标记为 `topic_analysis` 且不进入人工审核。BERTopic 主流程不依赖 LLM；LLM 仅用于主题命名、主题解释和图表解读。

### PDF 提取

用户上传 PDF 和模板文件，模板列名决定需要提取的字段。系统按模板输出结构化 CSV，并保留每个 PDF 的错误信息。

## 当前开发状态

V1 已冻结为稳定基线。V2 已完成 AI 题名摘要预筛选、盲态人工审核、人机对比、冲突裁决、最终结果与 BERTopic 来源衔接，当前进入页面显示逻辑和交互体验统一优化阶段。

仓库已建立 pytest 自动化测试，覆盖运行目录隔离、数据库迁移、记录身份、人工审核工作流、BERTopic 来源、PDF 独立性和主要 session state。当前工作区仍有尚未提交的 V2 修复，接手前应先阅读 `CODEX_HANDOFF.md` 并检查 Git 状态。

## 后续计划

- 用真实样例数据做完整端到端验收。
- 按实际回归风险继续补充自动化测试和逐页人工验收。
- 评估 API Key 加密或外部密钥管理。
- 长期多人使用前评估 PostgreSQL 和对象存储。
- 评估后台任务队列，用于长时间筛选、聚类和 PDF 提取。
- 统一 V2 页面宽度、卡片滚动、表单状态和响应式视觉。

## 注意事项

- 不要提交 `.env`、API Key、数据库、上传文件、导出文件或日志。
- `data/`、`uploads/`、`exports/` 是运行数据目录，不属于代码仓库内容。
- SQLite 适合早期小规模测试；长期多人在线使用建议升级到 PostgreSQL。
- Streamlit Community Cloud 的本地文件不保证长期持久化，只适合测试部署。
- 后续开发前先阅读 `CODEX_HANDOFF.md`、`PROJECT_CONTEXT.md`、`TODO.md` 和 `README.md`；`开发记录.md` 为本地内部记录。
