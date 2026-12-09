# ZenTao Bug Workflow

> 给 AI 一个禅道 Bug 号，它自己拉单、看图和备注、对照需求、分析根因、建分支、写代码、提 MR、回写禅道、清理现场。

一个把**禅道 Bug 处理全流程**固化成 AI 可执行规则的 Skill。适用于 Codex、WorkBuddy 等支持 `SKILL.md` 的 AI 编程助手。全部逻辑自带，无需安装任何外部 Skill。

---

## 🎯 它是什么

传统的「AI 帮你修 bug」往往只停在"读一下 bug 描述、给个改法"。这个 Skill 做的是**完整闭环**：

```text
禅道 Bug  ──►  拉取证据  ──►  分析 + 方案确认  ──►  独立 worktree 修复
    ▲                                                      │
    │                                                      ▼
  回写 resolved  ◄──  MR 合并  ◄──  创建 MR  ◄──  提交 / 推送
```

它不是一段提示词，而是 **规则文档（`SKILL.md` + 3 份 references）+ 4 个开箱即用的 Python CLI**。AI 按规则走流程，脚本负责和禅道 / GitLab 打交道。

---

## ✨ 核心功能

| 阶段 | 做什么 |
| --- | --- |
| **1. 拉取 Bug** | 通过禅道 API 拉单个 bug 或「迭代 + 指派人」批量 bug；自动展开相对图片 URL；可选生成 `sprint_bug/sprint-<id>/BUG-<bugId>.md` 跟踪文件 |
| **2. 深挖证据** | 强制读取备注流（`commented` / `edited`），**必须打开描述和备注里的图片**，与需求文档、原型、当前代码交叉验证，不偏信 bug 单结论 |
| **3. 方案门禁** | 输出「原因总结 / 修改方案 / 影响范围 / 数据修复评估 / 验证计划 / 风险点」后**停下来等你确认**；只有回复 `落代码` 或 `修复` 才允许改代码 |
| **4. 隔离修复** | 每个 bug、每个目标分支单独建 `fix-<bugId>-<target>` 分支和独立 `worktree`；按 `系统环境` 映射 develop / beta / release；生产问题禁止直连生产库 |
| **5. 提交与 MR** | commit 以 `fix-<bugId>` 开头；内置 `create_mr.py` 查重、推断 GitLab 地址、自动指派人；一条 bug 多目标分支分别建 MR |
| **6. 回写与收尾** | **所有 MR 合并后**才回写禅道 `resolved`（不会误关成 `closed`）；备注按固定 7 段模板填写；成功后自动清理 worktree 和本地分支 |

---

## 💡 为什么用它

- **一句话触发全流程**：说「分析一个 bug 123456」即可，不用手动复制 bug 内容、截图、备注给 AI。
- **不漏关键证据**：规则强制看备注和图片、对照需求文档，避免"只看标题就改代码"导致的误修。
- **不会改错分支**：worktree 强制隔离、分支命名和目标分支矩阵写死在规则里，多 bug 并行也不串台。
- **人始终在回路里**：方案必须确认才落代码，生产库操作只给 SQL 不直连，敏感信息写入文件前强制脱敏。
- **自包含、零外部依赖**：原来必须的 `$create-gitlab-mr` 已合并为内置脚本，clone 下来就能走完整链路。
- **凭据不落盘**：账号、密码、Token 全部走环境变量，脚本不会把它们写进仓库、commit 或 bug 记录。
- **默认可用、按需定制**：枚举、分支矩阵、分析关键词都有合理默认值和兜底逻辑，先用起来再调。

---

## 🚀 快速开始

### 1. 安装

```bash
git clone https://github.com/Gaoxiansheng/zentao-bug-workflow.git
```

把仓库放到你的 AI 助手的 skills 目录（Codex 一般是 `~/.codex/skills/`），或直接把 `SKILL.md` 和 `scripts/` 放进项目供 AI 读取。若需重命名，记得同步修改 `SKILL.md` 的 `name` 和 `agents/openai.yaml` 中的 `$<skill-name>`。

### 2. 配置环境变量

```bash
# bash / Git Bash
export ZENTAO_BASE_URL="https://你的禅道地址/zentao/"
export ZENTAO_ACCOUNT="your_account"
export ZENTAO_PASSWORD="your_password"
export GITLAB_TOKEN="your_gitlab_pat"
```

```powershell
# PowerShell
$env:ZENTAO_BASE_URL="https://你的禅道地址/zentao/"
$env:ZENTAO_ACCOUNT="your_account"
$env:ZENTAO_PASSWORD="your_password"
$env:GITLAB_TOKEN="your_gitlab_pat"
```

脚本直接读进程环境变量（`os.getenv`），**不会自动加载 `.env` 文件**；如需使用 `.env`，请自行 `source` 或配合 dotenv 工具。

### 3. 开始使用

在 AI 助手里直接说：

```text
分析一个 bug 123456
```

或者：

```text
按 sprintId 890 和指派人 zhangsan 批量拉取 bug
```

流程会先给分析结论和方案，等你回复 `落代码` / `修复` 后继续提交、提 MR、回写禅道。

---

## ⚙️ 环境变量一览

| 变量 | 作用 | 必需性 |
| --- | --- | --- |
| `ZENTAO_ACCOUNT` | 禅道账号 | **必须** |
| `ZENTAO_PASSWORD` | 禅道密码 | **必须** |
| `ZENTAO_BASE_URL` | 禅道地址；命令行 `--base-url` 优先级更高 | 推荐设置，替代占位符 |
| `ZENTAO_ASSIGNED_TO` | 批量拉取默认负责人；未设置时回退到 `ZENTAO_ACCOUNT` | 可选 |
| `GITLAB_TOKEN` | GitLab Personal Access Token（创建 MR 用） | **必须** |
| `GITLAB_URL` | GitLab 地址；未设置时从 `git remote origin` 自动推断 | 可选 |

> 生成 BUG md 时，相对图片 URL 展开优先用 `ZENTAO_BASE_URL`，未设置才回退到 `references/project_defaults.json` 的 `zentao.base_url`。

### 可保持默认、按需调整的配置

| 配置项 | 位置 | 保持默认的后果 | 何时调整 |
| --- | --- | --- | --- |
| 解决方案枚举 | `project_defaults.json` → `zentao.resolve.resolution_options`；`resolution_guide.md` | 脚本先实时读禅道实例的 `resolve-options`，读不到才用内置 24 项兜底 | 你的禅道枚举不同，或要统一团队归类口径 |
| 环境 → 分支矩阵 | `project_defaults.json` → `branch.by_system_environment` / `mr_targets_by_system_environment` | 环境名不在映射里时返回空，流程标记「待人工介入」，不会误操作 | 你的环境名或分支策略不同 |
| 初步分析关键词 | `scripts/sync_sprint_bugs.py` → `infer_analysis()` | 只影响生成 md 的「初步分析」文案，匹配不到走通用兜底 | 想让初步分析更贴合你的业务 |

### 可选的辅助 Skill（非必须）

以下 4 个仅用于辅助取证，没有它们 AI 仍能靠禅道备注、代码、需求文档推进分析，删除相关句子不影响主流程：

- `<config-center-skill>`：查配置中心
- `<k8s-log-skill>`：读 K8s 容器日志
- `<readonly-db-skill>`：只读数据库查询
- `<troubleshooting-skill>`：问题排查基础信息

---

## 📁 目录结构

```text
zentao-bug-workflow/
├── SKILL.md                          # 主工作流规则（触发、分析、分支、MR、回写、清理）
├── README.md
├── agents/
│   └── openai.yaml                   # Codex 界面元信息
├── references/
│   ├── project_defaults.json         # 项目级配置入口（优先读取）
│   ├── workflow.md                   # 详细流程、命令示例、API 坑位
│   └── resolution_guide.md           # 禅道解决方案枚举口径
└── scripts/
    ├── zentao_bug_api.py             # 禅道 API CLI
    ├── zentao_bug_sync.py            # 单 bug / 迭代批量同步统一入口
    ├── sync_sprint_bugs.py           # 迭代同步与 Markdown 渲染
    └── create_mr.py                  # GitLab MR 创建 CLI
```

---

## 🔧 常用命令

```bash
# 拉取单个 bug
python scripts/zentao_bug_sync.py sync-bug <bugId> --repo-root <repo>

# 批量拉取某迭代、某负责人的 bug
python scripts/zentao_bug_sync.py sync-sprint --repo-root <repo> --project-id <id> --assigned-to <account>

# 查看禅道原始返回 / 解决方案枚举
python scripts/zentao_bug_api.py raw bug-view-<bugId>.json
python scripts/zentao_bug_api.py resolve-options <bugId>

# 回写解决状态（--execute 才真正提交）
python scripts/zentao_bug_api.py resolve-bug <bugId> --resolution <code> --comment "<note>" --execute

# 创建 MR
python scripts/create_mr.py --source <source> --target <target> --title "<title>" --assignee <username>
```

---

## 📝 说明

- 所有示例中的 bug ID、项目 ID、人员账号、域名均为占位符，仓库不含任何公司内部信息或硬编码凭据。
- `sprint_bug/` 已在 `.gitignore` 中忽略，同步生成的 bug 记录不会被误提交。
- 禅道备注可能含测试账号、临时密码、客户数据；AI 可用于定位问题，但写入文件或对外输出前会脱敏。
- 禅道状态终态只到 `resolved`，`closed` 应由测试/验证角色在回归通过后执行。
