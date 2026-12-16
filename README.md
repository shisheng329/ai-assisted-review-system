# Literature Lab · AI 辅助文献筛选与分析系统

Literature Lab 帮助研究者在范围综述和系统综述中完成题名与摘要筛选。你可以用同一套标准让 AI 预筛、由研究者独立阅读，再集中处理分歧。导出结果后，仍能追溯每篇文献的判断依据。

**[查看 V2 源码](https://github.com/shisheng329/ai-assisted-review-system/tree/feature/v2-human-review)**　·　[筛选示例](#筛选示例)　·　[主题分析与全文提取](#主题分析与全文提取)　·　[本地运行](#本地运行)　·　[版本与部署](#版本与部署)

![分歧裁决工作台，左侧显示文献摘要和人机判断依据，右侧记录裁决决定与理由](docs/readme/resolve.png)

*一篇研究记录了公园改造前后的步数，但部分居民从未去过公园。这篇文献该不该纳入？研究者可以在同一页核对原文、AI 理由和人工意见。*

> 截图来自 **V2 人机协同版**，使用虚构题录和示例判断演示工作流程。仓库默认分支 `main` 提供 V1 代码。要复现图中的界面，请按下方命令直接克隆 V2 分支。

## 筛选示例

以「城市绿地与居民步行行为」为例。研究方案把居住地周边的绿地环境也视为一种暴露，要求研究报告步数、步行时长或距离等指标。下面用 8 条题录演示这条标准如何影响筛选。

### 1. 导入题录，确定筛选范围

在项目的**文献库**中上传 CSV、XLSX 或 XLS。一个项目可以保存多个文件，切换当前数据源后，可以按编号或标题搜索，点选一篇文献直接阅读摘要。开始筛选前，先核对文件名、总条数和有摘要的条数。

![文献库中选中 G01，右侧同步展示题名和摘要](docs/readme/data.png)

推荐保留下面三个字段。V2 在识别到标题和摘要、缺少编号列时，会按行生成编号。沿用原数据库的编号更方便回查全文。

| Record-id | Title | Abstract |
| --- | --- | --- |
| G01 | 社区公园更新与居民日均步数的变化 | 研究按居住地址分组，比较公园改造前后的日均步数。 |
| G02 | 滨水绿道可达性与通勤方式选择 | 摘要只报告步行与骑行合计的出行比例。 |
| G03 | 城市林冠覆盖与夏季地表温度 | 通过遥感影像估计植被覆盖与地表温度的关系。 |

### 2. 把研究方案写成可复用的筛选标准

在**筛选标准**中填写综述问题、纳入与排除条件、判断维度。可以用 AI 扩写草稿，查看中英文对照，再将确认过的筛选指令保存为一个版本。修改标准后，可以调出历史版本核对措辞。

本例中，最容易引发分歧的是如何定义「接触绿地」。将它写成具体规则后，人工审核和后续裁决都有据可查。

| 规则 | 示例写法 |
| --- | --- |
| 纳入 | 比较居住地周边绿地条件，并报告居民步数、步行时长或距离。允许按居住地址界定暴露。 |
| 待定 | 提及步行，但摘要只给出多种出行方式的合计值，需查看全文。 |
| 排除 | 仅研究地表温度等环境指标，未测量居民步行行为。 |

在**AI 预筛选**中选择数据和筛选指令，运行后按批次保存判断、置信度、理由和维度信息。每个已完成的预筛选批次都可以作为人工审核的起点。

### 3. 独立审核，提交后再看 AI 判断

人工审核按篇展示题名、摘要和来源信息。审核者选择**纳入、待定或排除**，选择排除时需填写原因，还可以添加标签和备注。系统自动保存判断和阅读位置，回来后可以只看未审核的记录。

![独立审核界面显示 G01 的摘要、排除原因、审核评论和底部翻篇操作](docs/readme/blind.png)

盲审期间，审核页面隐藏 AI 的决定、置信度和理由。全部记录审核完毕后，提交会锁定整批判断。若要再审，可以基于同一份预筛选结果新建批次。上图展示第 2 批的独立审核，下图回看已锁定的第 1 批。

### 4. 找到分歧，回到原文裁决

![第 1 批人机对照，8 条记录中有 5 条一致、1 条硬冲突、2 条软冲突](docs/readme/compare.png)

| 对照结果 | 本例 | 系统如何处理 |
| --- | ---: | --- |
| 判断一致 | 5 篇 | 沿用双方共同的判断，包括双方都选待定的情况。 |
| 硬冲突 | 1 篇 | 一方纳入、另一方排除，进入裁决队列。 |
| 软冲突 | 2 篇 | 一方待定、另一方纳入或排除，同样需要裁决。 |

**回到开头的 G01。** AI 认为研究报告了公园改造和步数，建议纳入。人工审核者认为没有确认居民实际使用公园，选择排除。核对方案后，研究者确认按居住地分组符合预设标准，因此将 G01 纳入全文复核，并把这条理由写入裁决记录。

裁决保存后锁定，原来的两份判断也会保留。对 G02 这类摘要信息不足的研究，裁决仍可选「待定」。**待定是一项已作出的判断，待裁决表示分歧还没有处理完。**

### 5. 分别导出筛选结果和审计记录

3 条分歧处理完毕后，本例得到 **3 篇纳入、2 篇待定、3 篇排除**。在最终结果页搜索 G01，可以从结果反查 AI 判断、人工意见和裁决依据。

![最终结果页显示各类判断的数量、文献检索、判断过程和两个下载入口](docs/readme/final.png)

- **题名摘要结果 CSV** 供下一阶段整理全文清单，包含每篇文献的阶段判断与处理状态。
- **完整审计 CSV** 供复核筛选过程，额外保留 AI 理由、人工排除原因、标签、评论和裁决理由等信息。

仍有分歧时可以导出阶段性文件。导出覆盖所选批次的全部记录，页面搜索和筛选条件只影响当前显示。这里的「纳入」表示通过题名摘要筛选，全文资格仍需另行评估。

## 主题分析与全文提取

### 用 BERTopic 探索文献主题

先确定要分析哪一组文献，再选择聚类范围。例如，选择本例的「题名摘要最终结果」并限定「仅纳入」，界面会显示 3 条可用记录。这个小样本用于演示选取范围，实际聚类应使用规模合适的语料。

![主题分析页可选题名摘要最终结果、AI 预筛选或独立数据集，并显示当前纳入范围](docs/readme/topics.png)

| 来源 | 适用场景 |
| --- | --- |
| 题名摘要最终结果 | 探索已形成阶段判断的文献，可选择仅纳入或纳入与待定。 |
| AI 预筛选结果 | 在人工审核前初步了解候选文献的主题分布。 |
| 独立上传的数据集 | 分析已整理好的语料，例如完成全文审核后的文献集。该文件独立于人工审核流程。 |

聚类由 BERTopic、SentenceTransformers 和 UMAP 等组件完成，可在分析记录中查看主题与图表。主题命名、主题解释和图表解读可选用大模型。首次运行时，文本嵌入模型可能需要下载。

### 按模板从 PDF 提取信息

在 **PDF 提取** 中上传全文和 CSV 或 Excel 模板。模板的列名决定要提取的字段。例如，针对绿地研究，可以将第一行写成以下内容。

```csv
研究地点,研究设计,样本量,绿地暴露定义,步行测量方式,随访时间,主要发现
```

选定模板和文件后运行提取，下载结构化 CSV，逐篇查看错误信息。复核 G01 时，可以重点对照「绿地暴露定义」和「步行测量方式」两列与原文方法部分。PDF 提取可独立使用。

## 本地运行

以下命令适用于 Windows PowerShell，建议使用 Python 3.11。首次安装包含主题分析依赖，可能需要一些时间。

```powershell
git clone --branch feature/v2-human-review https://github.com/shisheng329/ai-assisted-review-system.git
cd ai-assisted-review-system
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

$env:APP_EDITION = "v2"
$env:DATABASE_PATH = "data-v2/app-v2.db"
$env:UPLOADS_PATH = "uploads-v2"
$env:EXPORTS_PATH = "exports-v2"
.\.venv\Scripts\python.exe -m streamlit run app/main.py --server.port 8504
```

打开 [本地工作台](http://localhost:8504)，注册并登录，创建项目。将上面的示例题录表保存为 CSV 或 Excel 即可体验导入和阅读。截图里的项目与判断仅供演示，新安装的工作台从空项目开始。

使用 AI 预筛选、指令扩写或 PDF 智能提取前，在**账户与 API** 中配置服务商、模型与 API Key。使用外部模型时，相关文本会发送给所选服务商，调用费用按其规则计算。请先核对资料的使用权限，并将密钥和研究数据保留在仓库之外。

## 版本与部署

| 版本 | 代码分支 | 本地端口 | 默认数据位置 |
| --- | --- | --- | --- |
| V2 人机协同版 | [feature/v2-human-review](https://github.com/shisheng329/ai-assisted-review-system/tree/feature/v2-human-review) | 8504 | `data-v2/app-v2.db`、`uploads-v2/`、`exports-v2/` |
| V1 稳定基线 | [release/v1-stable](https://github.com/shisheng329/ai-assisted-review-system/tree/release/v1-stable) | 8502 | `data/app.db`、`uploads/`、`exports/` |

<details>
<summary>从 V1 复制数据到 V2</summary>

在 V2 分支运行 [迁移脚本](https://github.com/shisheng329/ai-assisted-review-system/blob/feature/v2-human-review/scripts/migrate_v1_to_v2.py)。已有 V1 数据时，在首次启动 V2 前执行，以便使用全新的目标路径。

```powershell
.\.venv\Scripts\python.exe scripts/migrate_v1_to_v2.py `
  --source-db data/app.db `
  --target-db data-v2/app-v2.db `
  --source-uploads uploads `
  --target-uploads uploads-v2 `
  --source-exports exports `
  --target-exports exports-v2
```

脚本在数据库副本上迁移。源与目标相同、目标数据库或目标目录已存在时会停止。部署时为两个版本分别配置数据库、上传目录、导出目录和持久化卷。

</details>

<details>
<summary>运行 V1 或回退到稳定基线</summary>

在独立的工作目录和新的 PowerShell 会话中使用 `release/v1-stable` 分支，稳定标签为 `v1-stable-before-human-review`。确认环境变量指向 V1 数据目录。

```powershell
git switch release/v1-stable
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app/main.py --server.port 8502
```

访问 [V1 本地工作台](http://localhost:8502)。切换代码版本时，V2 的新增记录仍保存在 V2 数据目录中。

</details>

<details>
<summary>部署方式与代码结构</summary>

- **本地 Docker 测试**　V1 可使用 `docker compose up -d --build`，访问 [应用](http://localhost:8503) 或 [健康检查](http://localhost:8503/health)。V2 部署前请按 [V2 环境变量示例](https://github.com/shisheng329/ai-assisted-review-system/blob/feature/v2-human-review/deploy/v2.env.example) 配置独立路径和卷。
- **服务器部署**　参阅 [部署文档](deploy/README.md)，使用 Python 虚拟环境、systemd 和 Nginx。
- **在线演示**　参阅 [Streamlit Community Cloud 指南](deploy/STREAMLIT_CLOUD.md)。云端临时文件系统适合试用，长期保存研究记录需要持久化存储。

| 目录 | 主要职责 |
| --- | --- |
| `app/main.py`、`app/ui.py` | Streamlit 入口、登录态、导航和共用界面组件 |
| `app/modules/` | 项目、文献库、筛选、审核、聚类和 PDF 页面 |
| `app/services/` | SQLite 存储、模型调用、审核与裁决规则、分析和导出 |
| `app/i18n/` | 中英文界面文案 |
| `tests/` | 数据隔离、记录关联、审核锁定、裁决和导出等自动化检查 |

</details>
