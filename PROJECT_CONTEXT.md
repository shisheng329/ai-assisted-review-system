# 项目上下文：AI 驱动文献筛选与分析系统

## 1. 产品定义

本项目是基于 `Streamlit + SQLite` 的多用户、多项目 AI 辅助文献筛选与分析系统，服务于范围综述、系统综述、证据图谱和小型研究团队。

系统把题录导入、结构化筛选标准、AI 题名摘要预筛选、人工独立审核、冲突裁决、最终结果、BERTopic 主题分析和 PDF 信息提取组织在同一项目空间内。

## 2. 当前产品边界

当前系统支持：

- 用户注册、邮箱登录、项目和个人 API 配置。
- CSV/XLSX/XLS 题录管理和当前数据源。
- 结构化筛选标准、Prompt 组装、双语对照和版本历史。
- AI 题名摘要预筛选。
- V2 单审核者盲态人工审核。
- AI—人工比较、冲突裁决和题名摘要最终结果。
- BERTopic 主题分析及 AI 主题解释。
- PDF 模板化信息提取。

当前不包含：

- 全文纳入排除筛选工作流。
- 双审核者或多人实时协作。
- 独立模型评测中心。
- Agent 自主工作流。
- PostgreSQL、对象存储或生产级后台任务队列。

## 3. V1 / V2 架构

### V1 稳定版

- 稳定分支：`release/v1-stable`。
- 稳定标签：`v1-stable-before-human-review`。
- 默认端口：8502。
- 数据库：`data/app.db`。
- 上传目录：`uploads`。
- 导出目录：`exports`。

V1 不包含 V2 人工审核表，不允许在 V1 数据库上执行 V2 migration。

### V2 人机协同版

- 开发分支：`feature/v2-human-review`。
- 环境标识：`APP_EDITION=v2`。
- 默认端口：8504。
- 数据库：`data-v2/app-v2.db`。
- 上传目录：`uploads-v2`。
- 导出目录：`exports-v2`。

V2 分支未设置 `APP_EDITION` 时默认按 V2 路径运行，但启动时仍应显式设置 V2 的数据库和文件目录环境变量。

V1 和 V2 必须使用独立分支、端口、数据库和文件目录。修改 V2 时不得切换、迁移或覆盖 V1。

## 4. 页面结构

未登录状态包括产品介绍首页、登录和注册。

登录后但未进入项目时包括项目列表和个人资料/API 配置。

进入项目后主要页面顺序为：

1. 仪表盘。
2. 数据接入。
3. 筛选设置。
4. 文献筛选。
5. 聚类分析。
6. PDF 提取。
7. 个人资料。

V2 文献筛选页包含四个标签：AI 预筛选、人工审核、分歧裁决、题名摘要最终结果。

## 5. 核心业务逻辑

### 数据接入

- 支持 CSV、XLSX、XLS。
- 标准字段为 `Record-id`、`Title`、`Abstract`，可兼容常见大小写和分隔形式。
- 数据文件用途分为 `screening` 和 `topic_analysis`。
- 项目可保存多个数据文件并选择当前数据源。

### 筛选设置与 AI 预筛选

- 筛选标准使用综述配置、纳入/排除标准和动态 `D1..Dn` 结构化维度。
- 每个维度包含领域名称、定义、正向信号、代理信号、Yes/Unclear/No 规则、不应排除情况和致命不匹配情况。
- AI 扩写是可选流程。
- Prompt 必须保存并设为 active 后才能执行筛选。
- 筛选运行冻结数据源、Prompt/标准版本、API、模型、参数和输出 schema。
- 模型不得覆盖源记录的 `record_id` 和 `title`。

### V2 人工协同

- 人工审核从 completed AI run 创建独立批次。
- 审核完成前保持盲态，不返回 AI 比较信息。
- 支持 Include、Maybe、Exclude、排除原因、标签和评论。
- Exclude 必须填写排除原因。
- 批次完成前必须审核全部记录。
- 完成后人工记录锁定，重新审核创建新批次。
- 比较状态为 agreement、hard conflict、soft conflict 或 pending。
- 只允许对冲突记录裁决，裁决理由必填，最终 Exclude 还需排除原因。
- 裁决记录不可覆盖。
- 最终结果动态计算，不使用冗余最终结果表。

### BERTopic

- 支持题名摘要最终结果、AI 预筛选结果、独立上传数据集三类来源。
- 最终结果可选择 Include 或 Include + Maybe。
- 独立聚类数据使用 `topic_analysis` 用途，不进入人工审核。
- BERTopic 必须在有总超时的子进程中运行。
- LLM 只用于主题命名、主题解释和图表解读。

### PDF 提取

- PDF 模板、文件、运行和结果保持独立。
- 模板列决定结构化提取字段。
- 单文件失败不阻断其他文件。
- PDF schema 不引用人工审核表。

## 6. 数据模型

SQLite schema 位于 `app/services/db.py`，V2 使用 `schema_versions` 管理兼容迁移。

| 概念 | 主要表 |
| --- | --- |
| 用户与会话 | `users`、`sessions` |
| API 配置 | `api_configs` |
| 项目与题录 | `projects`、`data_files` |
| 标准与 Prompt | `criteria_snapshots`、`prompt_versions` |
| AI 筛选 | `screening_runs`、`screening_results` |
| 人工审核 | `human_review_runs`、`human_reviews` |
| 分歧裁决 | `adjudications` |
| 聚类与解释 | `topic_runs`、`topic_interpretations` |
| PDF 提取 | `pdf_templates`、`pdf_files`、`pdf_runs`、`pdf_results` |

V2 关键字段：

- `data_files.purpose`。
- `screening_results.record_key`。
- `topic_runs.human_review_run_id`。

`record_key` 使用 `data_file_id + row_index` 生成确定性 UUIDv5，与用户提供的 `Record-id` 分离。

## 7. 禁止破坏的产品不变量

1. 人工独立审核必须保持盲态。
2. 审核完成前，页面和服务层均不得暴露 AI 判断、理由或汇总。
3. AI、人工和裁决结果必须独立保存，不得互相覆盖。
4. 完成人工审核后记录锁定，重新审核创建新批次。
5. 裁决不可原地覆盖。
6. 最终结果必须动态计算并可追溯，不得擅自新增冗余最终结果表。
7. `record_key` 生成规则不得随意改变。
8. BERTopic 必须保持受控子进程和超时。
9. PDF 提取必须与人工审核解耦。
10. V1 数据和目录不得被 V2 修改。

## 8. 技术栈

- 应用框架：Streamlit。
- 数据库：SQLite。
- 数据处理：Pandas、openpyxl、xlrd。
- LLM 调用：httpx 和供应商兼容 transport。
- 聚类：BERTopic、UMAP、HDBSCAN、SentenceTransformers、scikit-learn。
- 图表：Plotly。
- PDF：pypdf。
- 测试：pytest。

## 9. 重要代码位置

| 路径 | 作用 |
| --- | --- |
| `app/main.py` | 入口、认证、导航和页面 shell |
| `app/session_state.py` | 会话级状态与任务锁 |
| `app/ui.py` | 公共 UI、宽度和滚动逻辑 |
| `app/modules/` | 页面模块 |
| `app/services/db.py` | schema 和迁移 |
| `app/services/human_review.py` | 人工协同领域逻辑 |
| `app/services/runtime.py` | V1/V2 路径选择 |
| `scripts/migrate_v1_to_v2.py` | 隔离迁移命令 |
| `deploy/v2.env.example` | V2 环境变量参考 |
| `tests/` | 自动化测试 |

## 10. 后续开发原则

- 下一阶段默认只修改 V2。
- 根据用户逐页截图或 Figma 反馈做局部 UI/UX 修改。
- 不重复已经完成的功能。
- 不修改已验证的核心筛选、人工审核、裁决或最终结果逻辑。
- 不重新设计 Prompt。
- 不增加模型评测模块。
- 不把系统改造成 Agent。
- 不进行与 UI/UX 无关的大规模重构。
- 未经允许禁止开启 subagent。
- 修改前必须检查 `CODEX_HANDOFF.md`、Git 状态和现有 diff。
- 隐私文件、数据库、上传、导出、日志和缓存不得公开提交。
