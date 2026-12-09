# ZenTao Bug Workflow

脱敏后的通用版禅道 Bug 处理工作流 Skill。已从内部版本移除公司域名、个人路径、真实账号和内部 ID。

**默认即可使用**：下面所有配置都是按需调整，不影响脚本运行。

## 一、运行时必须提供：账号密码

脚本不存储任何账号密码，每次运行通过环境变量提供：

```bash
# bash / Git Bash
export ZENTAO_ACCOUNT="your_account"
export ZENTAO_PASSWORD="your_password"
```

```powershell
# PowerShell
$env:ZENTAO_ACCOUNT="your_account"
$env:ZENTAO_PASSWORD="your_password"
```

> 脚本直接从进程环境变量读取（`os.getenv`），**不会自动加载 `.env` 文件**。如需用 `.env`，请自行 `source` 或配合 dotenv 工具。

## 二、禅道地址：用环境变量

**推荐做法**：设置 `ZENTAO_BASE_URL` 环境变量即可，不用改仓库里的任何文件。三个脚本的优先级是 **命令行 `--base-url` > 环境变量 > 脚本内占位符**，环境变量会直接覆盖占位符。

```bash
export ZENTAO_BASE_URL="https://你的禅道地址/zentao/"
```

生成 BUG md 时，把 `/zentao/file-read-xxx.png` 这类相对图片路径展开成完整 URL，优先用 `ZENTAO_BASE_URL`，未设置时才回退到 `references/project_defaults.json` 的 `zentao.base_url`。

批量拉取的默认负责人可用 `ZENTAO_ASSIGNED_TO`；未设置时依次回退到 `ZENTAO_ACCOUNT` 和 `project_defaults.json` 的 `zentao.default_assigned_to`。

## 三、可保持默认、按需调整的内容

| 配置项 | 位置 | 保持默认的后果 | 何时需要调整 |
| --- | --- | --- | --- |
| 解决方案枚举 | `project_defaults.json` → `zentao.resolve.resolution_options`；`resolution_guide.md` | 脚本优先实时读取禅道实例的 `resolve-options`，读不到才用内置 24 项兜底 | 你的禅道枚举不同，或需要统一团队归类口径 |
| 环境 → 分支矩阵 | `project_defaults.json` → `branch.by_system_environment` / `mr_targets_by_system_environment` | 环境名不在映射里时脚本返回空，流程规定标记"待人工介入"，不会误操作 | 你的环境名或分支策略不同 |
| 初步分析关键词 | `scripts/sync_sprint_bugs.py` → `infer_analysis()` | 只影响生成的 BUG md 中"初步分析"章节文案；匹配不到走通用兜底 | 想让初步分析更贴合你的业务 |
| 外部技能引用 | 见下方"外部 Skill 依赖" | 见下方分类 | 见下方分类 |

以上均可先保持默认，使用者按需自行调整。

## 四、外部 Skill 依赖

### 必须：0 个（原必须的创建 MR 能力已内置）

原来依赖外部 `$create-gitlab-mr` 的 MR 创建能力，现已合并为本 skill 自带的 `scripts/create_mr.py`，并同步改写了 `SKILL.md` 和 `workflow.md` 的引用。上传后无需再装任何外部 skill 即可走完整流程。

该脚本需要的环境变量：

| 变量 | 作用 | 必需性 |
| --- | --- | --- |
| `GITLAB_TOKEN` | GitLab Personal Access Token | **必须**，未设置时脚本停止并提示 |
| `GITLAB_URL` | GitLab 实例地址 | 可选，未设置时从 `git remote origin` 自动推断 |

脚本还能用 `--url`、`--project` 显式覆盖地址和项目路径；默认从 `origin` remote 推断。支持 `--draft`、`--remove-source`、`--assignee`，并会查重避免重复创建 MR。

### 非必须：4 个

- `<config-center-skill>`（原 `$config-center-first`）：查配置中心
- `<k8s-log-skill>`（原 `$k8s-container-log-reader`）：读 K8s 容器日志
- `<readonly-db-skill>`（原 `$mysql-readonly-query`）：只读数据库查询
- `<troubleshooting-skill>`（原 `$wenti-paicha`）：问题排查基础信息

这 4 个只出现在 `SKILL.md:57` 一句话里，措辞是"**可以**直接结合……用查询结果辅助定位根因"，是辅助取证手段，不是硬性门禁。没有它们时，agent 仍可用禅道备注、代码、需求文档推进分析；直接把这句话整段删除也不影响主流程。

## 五、目录结构

- `SKILL.md`：主工作流规则（触发、分析、分支、MR、回写、清理）
- `references/project_defaults.json`：项目级配置入口，优先读取
- `references/workflow.md`：详细流程、命令示例、API 坑位
- `references/resolution_guide.md`：禅道解决方案枚举口径
- `scripts/zentao_bug_api.py`：禅道 API CLI
- `scripts/create_mr.py`：GitLab MR 创建 CLI（从 `create-gitlab-mr` 合并而来）
- `scripts/sync_sprint_bugs.py`：迭代批量同步与 Markdown 渲染
- `scripts/zentao_bug_sync.py`：`sync-bug` / `sync-sprint` 统一入口
- `agents/openai.yaml`：OpenAI Codex 界面元信息

## 六、常用命令

```bash
python scripts/zentao_bug_sync.py sync-bug <bugId> --repo-root <repo>
python scripts/zentao_bug_sync.py sync-sprint --repo-root <repo> --project-id <id> --assigned-to <account>
python scripts/zentao_bug_api.py login
python scripts/zentao_bug_api.py resolve-options <bugId>
python scripts/zentao_bug_api.py resolve-bug <bugId> --resolution <code> --comment "<note>" --execute
python scripts/create_mr.py --source <source> --target <target> --title "<title>" --assignee <username>
```

## 说明

- **Skill 名**：`SKILL.md` frontmatter 的 `name` 与 `agents/openai.yaml` 里的 `$<skill-name>` 需保持一致；重命名时两处同步改，不重命名无需动。
- 原版本中的调试脚本 `probe.py`、`dl.py` 和 `__pycache__` 已移除。
- 示例中的 bug ID、项目 ID、人员账号均替换为占位符。
- `sprint_bug/` 已在 `.gitignore` 中忽略，避免同步生成的 bug 记录被提交。
