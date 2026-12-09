---
name: zentao-bug-workflow
description: 用于各项目仓库内的禅道 Bug 工作流。当用户说“分析一个bug”“分析bug”、直接给出一个禅道 bug 号、要求按 bugId 拉取/分析单个 bug、按 sprintId 和指派人批量拉取 bug、为某个 bug 创建与目标分支匹配的修复分支（如 `fix-bugId-dev`、`fix-bugId-beta`、`fix-bugId-rls`）、明确要求把分析和修复过程记录到 `sprint_bug/sprint-编号/BUG-bugId.md`、在用户用 `落代码` / `修复` / `修复 bugId` 确认后继续代码修复、推送后创建 MR、通过禅道 API 回写解决状态、以及解决后清理本地 worktree 和修复分支时使用。
---

# ZenTao Bug Workflow

## Overview

这个 skill 约束各项目仓库里的禅道 Bug 处理流程，只走禅道 API，不走 CSV，不再绑定某一个具体项目仓库。

它覆盖这些入口：

- 用户说“分析一个bug”“分析bug”并给出或随后补充 bug 号
- 用户直接给出一个禅道 bug 号
- 按 `bugId` 拉取并分析单个 bug；只有用户明确要求创建 md 文档时，才生成或更新本地跟踪文件
- 按 `sprintId + assignedTo` 批量拉取某个迭代、某个负责人的 bug 列表

如果批量拉取时用户没有显式指定 `assignedTo`，默认按 `ZENTAO_ASSIGNED_TO`、`ZENTAO_ACCOUNT`、`references/project_defaults.json` 的 `zentao.default_assigned_to` 顺序读取。`zentao.default_assigned_to` 只作为最后兜底配置，不要在流程里写死具体人员。

处理任何 bug 之前，先读取 `references/project_defaults.json`。这个文件是项目级定制入口，用来定义：

- worktree 强制规则
- 解决完成后的 worktree 与本地分支清理规则
- 修复方案确认口令和执行门禁
- 本地验证默认策略
- 结果回复格式
- Bug 分析过程
- Bug 分析注意点
- 需求文档优先级
- 系统环境到基线分支的映射
- MR 指派规则
- MR 创建脚本用法（内置 `scripts/create_mr.py`，依赖 `GITLAB_TOKEN`）
- commit 命名规则
- MR 备注规范
- 并行处理时的默认推理等级
- 不确定时如何标记并等待人工介入

## Preconditions

- 默认分析阶段不要创建或更新 `sprint_bug/sprint-<id>/BUG-<bugId>.md`；只有用户明确说要创建 md 文档、同步到 md、记录到 sprint_bug 或类似指令时，才要求当前工作区能找到 `sprint_bug/` 目录并落盘
- 解决 bug 时必须先新开独立 `worktree`，不允许直接在主工作区或已有 bug 的 `worktree` 里处理
- 禅道账号密码优先从 `ZENTAO_ACCOUNT`、`ZENTAO_PASSWORD`、`ZENTAO_BASE_URL` 读取；如果用户显式给了账号信息，再按用户输入执行
- 这个 skill 不应把密码写入仓库文件、提交信息或 bug 记录文件
- 禅道备注里可能包含测试账号、临时密码、环境地址、客户数据等敏感信息；这些信息可以作为分析证据读取，但写入 `BUG-<bugId>.md`、回复用户、提交 MR 或 commit 前必须先脱敏，尤其不能把密码、验证码、token、cookie、密钥写回仓库或对外输出

## Trigger and Analysis Defaults

- 当用户说“分析一个bug”“分析bug”，或直接给出一个看起来像禅道 bugId 的数字时，使用本 skill；如果上下文无法判断该数字是否为 bugId，再向用户确认。
- 初始分析默认只拉取禅道数据、读取证据、查询必要的环境信息并输出分析结论；不要默认创建 `BUG-<bugId>.md`。
- 当用户没有明确说“创建 md 文档”“同步到 md”“记录到 sprint_bug”等，禁止把 bug 信息同步到 `sprint_bug/sprint-<id>/BUG-<bugId>.md`。
- 只有在用户明确要求落代码，或在方案确认后回复 `落代码`、`执行落代码`、`修复`、`执行修复`、`修复 <bugId>`、`执行修复 <bugId>` 时，才进入代码修改阶段。
- 落代码时如新增注释，使用中文注释；不要改变被修改文件的原始编码格式。

## Environment Data Access

- 先从 bug 的 `系统环境`、描述、备注和项目配置判断是否为生产问题。生产问题通常包括 `PROD`、`生产`、线上环境，以及公司定义为生产等价的环境；不确定时先问用户。
- 分析非生产环境 bug 时，可以直接结合 `<config-center-skill>`、`<k8s-log-skill>`、`<readonly-db-skill>`、`<troubleshooting-skill>` 查询配置中心、K8s 日志、只读数据库和问题排查基础信息，用查询结果辅助定位根因。
- 分析生产问题时，不要直接查询生产数据库。需要数据库证据时，把要查询的 SQL 发给用户执行；给用户的生产 SQL 必须以 `\G` 结尾，方便在 Linux MySQL 客户端查看。
- 生产问题仍可按现有权限读取禅道、代码、需求文档、非敏感配置和日志；涉及生产数据访问、客户敏感信息或写操作时，先让用户确认。

## Parallel Execution

解决 bug 时，`worktree` 不是可选项，而是强制前置条件。并行处理时，如果用户还明确允许开子 agent，则默认并行策略如下：

- 主线复杂决策：`xhigh`
- 并行子 agent：`high`

这里的“主线复杂决策”包括：

- 是否继续修复还是转人工介入
- `resolution` 归类
- 根因与影响范围定性
- MR 合并后是否满足禅道 resolve 条件

这里的“并行子 agent”适合负责：

- 单 bug 独立修复
- 定向测试
- 独立 worktree 内的文档补充

如果用户显式覆盖推理等级，优先听用户；否则按上述默认值执行。

## Workflow

### 1. 拉取 bug

默认拉取 bug 只用于分析，不落本地 md；只有用户明确要求创建 md 文档、同步到 md 或记录到 `sprint_bug` 时，才生成/更新 `BUG-<bugId>.md`。

优先使用本 skill 自带脚本：

- 单个 bug：`scripts/zentao_bug_sync.py sync-bug`
- 批量拉取：`scripts/zentao_bug_sync.py sync-sprint`

如果只是查看禅道原始返回，可直接使用本 skill 自带的 `scripts/zentao_bug_api.py`。

拉取 bug 基础信息后，不能只看标题、描述和同步出来的 Markdown。还必须补看该 bug 的备注流：

- 必须读取 `bug-view-<bugId>.json` 里的 `actions`
- 必须重点提取 `commented`、`edited` 两类动作中的备注内容
- 必须检查备注里的图片；备注图片和 bug 描述里的图片一样，都是一手证据，不能只看图片 URL 不打开
- 如果备注里有“已手工修复数据”“只剩某个场景待改造”“测试账号/环境信息”“转派说明”等信息，分析时必须纳入证据链，不能忽略
- 如果批量拉取后要分析某个具体 bug，进入分析前仍然要对该 bug 单独补拉一次备注和备注图片

用户明确要求落 md 时，bug 记录统一落到：

- `sprint_bug/sprint-<id>/BUG-<bugId>.md`

如果是批量拉取且用户要求同步 md，迭代汇总页同步落到：

- `sprint_bug/sprint-<id>/README.md`

同步脚本还会补充这些标准化处理：

- 把 bug 描述中的相对图片地址展开成可直接访问的完整禅道 URL
- 拉取 bug 后，必须额外查看备注中的文字和图片；不要把同步脚本产出的基础 Markdown 误当成完整证据
- 根据 `系统环境` 生成推荐基线分支
- 为单 bug 文件补齐 `待确认与人工介入` 区块
- 如果 bug 描述里包含图片，后续分析时必须实际打开图片查看内容；图片属于一手证据，不能只看标题、文字描述或图片 URL 就下结论
- 如果 bug 备注里包含图片，后续分析时也必须实际打开图片查看内容；备注图片与 bug 描述图片同等重要

#### 快速拉取备注与图片

下面方法用于“先快速把备注时间线和备注图片拉出来看”。默认命令相对 `skill` 目录执行；如果当前不在 skill 目录，请把 `scripts/...` 替换成该 skill 的绝对路径。

1. 直接拉取 bug 原始详情，原始备注流在返回体的 `actions` 字段里：

```bash
python scripts/zentao_bug_api.py raw bug-view-<bugId>.json
```

2. 如果只想快速看备注时间线和备注图片，用下面这段脚本做定向提取：

```bash
python3 - <<'PY'
import html
import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

sys.path.insert(0, str(Path("scripts").resolve()))
import zentao_bug_api

bug_id = "123456"
base_url = os.getenv("ZENTAO_BASE_URL", zentao_bug_api.DEFAULT_BASE_URL)
client = zentao_bug_api.ZenTaoBugApiClient(
    base_url,
    os.getenv("ZENTAO_ACCOUNT"),
    os.getenv("ZENTAO_PASSWORD"),
    30,
)
client.login()
data = client.call_path(f"bug-view-{bug_id}.json")["data"]

for action in sorted(data.get("actions", {}).values(), key=lambda item: item.get("date", "")):
    if action.get("action") not in {"commented", "edited"}:
        continue

    raw_comment = action.get("comment") or ""
    image_urls = [
        urljoin(base_url, src)
        for src in re.findall(r'<img[^>]*src="([^"]+)"', raw_comment, flags=re.IGNORECASE)
    ]

    text = raw_comment.replace("\r", "")
    text = re.sub(r"<br\\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(p|div|li|tr|h[1-6]|span)>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).replace("\xa0", " ").strip()

    print("===")
    print(action.get("date", ""), action.get("actor", ""), action.get("action", ""))
    print(text or "（空备注）")
    for image_url in image_urls:
        print("图片:", image_url)
PY
```

3. 拿到备注图片 URL 后，必须实际打开图片查看内容，不能只记录链接不看。

4. 如果备注中含账号、密码、token、cookie、客户敏感数据：

- 可以用于定位问题
- 但写入本地 bug 文件、回复用户、提交 MR 前必须脱敏
- 除非业务上绝对必要，否则不要把整段敏感备注原文复制进仓库文件

### 2. 创建修复分支

创建修复分支前，必须先规划独立 `worktree`。每个 bug 的每个目标分支都要有自己的 `worktree`，不允许在主工作区直接修 bug，也不允许多个 bug 共用一个 `worktree`。

每个 bug 的每个目标分支都必须使用自己的修复分支，不允许一条 bug 分支同时承担 `develop`、`beta`、`release` 多个目标分支的提审。

如果 bug 标题包含“私有云”，它不适用下面的 `develop` / `beta` / `release` 默认分支矩阵。必须先询问用户要修改和提审的真实分支名；未得到明确分支名前，不创建修复分支、worktree 或 MR，也不改代码。确认分支后，只基于用户指定分支创建 `fix-<bugId>-<branch-slug>` 和独立 worktree；MR 目标分支就是用户指定分支。多个私有云目标分支要分别建分支、worktree、提交和 MR。

命名与基线约束如下：

- 提给 `develop` 的 MR：必须从 `origin/develop` 或该环境映射到的 `develop` 基线拉分支，分支名固定为 `fix-<bugId>-dev`
- 提给 `beta` 的 MR：必须从 `origin/beta` 拉分支，分支名固定为 `fix-<bugId>-beta`
- 提给 `release` 的 MR：必须从 `origin/release` 拉分支，分支名固定为 `fix-<bugId>-rls`
- 如果一个 bug 需要同时覆盖多个目标分支，必须分别建分支、分别改代码、分别提交、分别创建 MR；不要复用同一个 source branch 去提多个 target branch

默认命令示例：

```bash
git fetch origin develop beta release
git branch fix-<bugId>-dev origin/develop
git worktree add ../<repo-name>-bug-<bugId>-dev fix-<bugId>-dev
git branch fix-<bugId>-beta origin/beta
git worktree add ../<repo-name>-bug-<bugId>-beta fix-<bugId>-beta
git branch fix-<bugId>-rls origin/release
git worktree add ../<repo-name>-bug-<bugId>-rls fix-<bugId>-rls
```

默认 MR 目标分支矩阵：

- `QA2` -> 1 个 MR：`fix-<bugId>-dev` -> `develop`
- `uatregion` -> 2 个 MR：`fix-<bugId>-dev` -> `develop`，`fix-<bugId>-beta` -> `beta`
- `uatstable` / `huawei` / `PROD` -> 3 个 MR：`fix-<bugId>-dev` -> `develop`，`fix-<bugId>-beta` -> `beta`，`fix-<bugId>-rls` -> `release`

如果目标分支已经存在，只切换到该分支，不要把多个 bug 混在一个分支里，也不要从别的 bug 分支继续切。遇到 `系统环境` 无法映射到基线分支或 MR 目标分支时，不要猜，先在 bug 文件里标记 `待人工介入`。

如果对应 bug 分支已经存在，但还没有独立 `worktree`，也必须补建 `worktree` 后再处理，不要在主工作区直接复用该分支。

如果你先在某个目标分支上完成修复，后续还需要把同一 bug 带到别的目标分支，默认做法是：

- 先保留已经确认正确的改动内容
- 再切到对应基线分支新建对应命名的 bug 分支
- 将正确改动移植过去
- 不要直接拿 `fix-<bugId>-dev` 去提 `beta/release`，也不要拿 `fix-<bugId>-rls` 去提 `develop/beta`
- 移植时必须严格遵守用户已确认的修复方案；如果目标分支与已修分支存在代码结构、业务逻辑、依赖版本、数据流或已有修复状态差异，不能自行调整方案继续改，必须记录差异并重新让用户确认

### 3. 先记录，再改代码

开始分析前不要强制要求 `BUG-<bugId>.md` 已存在；只有用户明确要求创建 md 文档、同步到 md 或记录到 `sprint_bug` 时，才确认或创建对应的 `BUG-<bugId>.md`。

如果用户要求创建或维护本地 bug 文件，修复过程中必须持续更新本地 bug 文件，至少要补齐这些内容：

- `处理记录`
- `根因分析`
- `修复方案`
- `数据修复评估`
- `验证记录`
- `待确认与人工介入`

解决 bug 时，除上述结构外，还必须完善并持续维护下面 6 项“闭环信息”。如果用户要求维护 `BUG-<bugId>.md`，这些信息必须在分析和修复阶段就写入该文件；无论是否落 md，MR 备注、禅道解决备注和回复用户的结论都要保持一致：

- `产生原因：` 追根溯源，描述此 bug 的根本原因（不是表象）
- `解决方案：` 如何处理并解决此 bug（包含关键改动点）
- `影响范围：` 评估本次代码变更影响的模块、功能点、场景
- `防治措施：` 如何防止同类问题再次发生（用例、守护、规范、巡检等）
- `MR：` bug 修复相关代码提交记录地址（多条 MR 需全部列出）
- `数据修复：` 评估受影响数据是否需要修复；如需架构评估，写明责任人与后续动作

分析 bug 时，不能直接相信 bug 单上的结论。需求文档、关联需求、原型或故事卡是第一准则。

- 先对照需求文档、关联需求、原型、故事卡，再看 bug 描述、截图、备注、备注图片和当前代码行为
- 如果禅道 bug 里有图片，必须先打开图片，把图片内容作为一手证据，与文字描述、需求文档和代码行为交叉验证
- 如果禅道 bug 备注里有图片，也必须先打开图片，把图片内容与备注文字、需求文档和代码行为交叉验证
- 如果 bug 标题、描述、后续备注、备注图片之间互相冲突，不能只选对自己有利的一段；必须在分析结论中记录冲突点；如果用户要求维护本地 bug 文件，也写入该文件，并决定是继续排查还是转人工确认
- 如果备注明确写了“数据已修复”“仅某个场景还需改造”“已手工处理部分数据”“复现依赖某个临时账号/租户”，必须把这些信息纳入分析结论，并在分析结论中以脱敏方式记录摘要；如果用户要求维护本地 bug 文件，也写入该文件
- 即使根因已经明确，也必须单独评估此问题影响的相关数据是否需要执行修复；如果需要找架构评估，要把结论、责任人和后续动作写入分析结论；如果用户要求维护本地 bug 文件，也写入该文件
- 只有在证据能够支持“当前代码行为与需求不符”时，才允许进入代码修改
- 如果需求文档缺失、需求表述冲突、或现有证据不足以证明代码一定有问题，不能直接改代码，必须转人工确认

分析时先判断 bug 是否真实存在：

- 先确认当前环境是否还能复现，或当前行为是否本来就符合预期
- 如果结论是“问题不存在”或“当前无法稳定复现”，要把证据写入分析结论；如果用户要求维护本地 bug 文件，也写入该文件
- 这种场景不要继续按代码缺陷归类，禅道 `resolution` 应标记为 `notrepro`（`无法重现`）

如果已经准备通过禅道 API 标记解决，且用户要求维护本地 bug 文件，必须先把同样的分析和解决备注写入本地文件，再执行 API 回写。

如果分析或解决方案存在任何不确定性，不能当成确定结论继续推进。要先把不确定点写进分析结论；如果用户要求维护本地 bug 文件，也写入 `待确认与人工介入`，标记状态，再等待人工介入。

获取到足够信息并形成可执行方案后，不能直接改代码。必须先向用户总结并等待确认：

- 初始的“修 bug”“处理这个 bug”“解决 bug”只代表进入 bug 分析与解决流程，不代表允许开始代码修改
- 必须先输出 `原因总结`、`修改方案`、`影响范围`、`数据修复评估`、`验证计划`、`风险与回归点`
- 如果用户要求维护 `BUG-<bugId>.md`，同一份方案摘要必须写入 `根因分析`、`修复方案`、`数据修复评估`、`验证记录` 或 `待确认与人工介入`
- 输出方案后必须停止在方案确认阶段，并提示用户：如确认执行，单 bug 场景回复 `落代码` 或 `修复`；多 bug 或上下文不明确时回复 `落代码 <bugId>` 或 `修复 <bugId>`
- 允许的执行确认命令不带 `/`，包括 `落代码`、`执行落代码`、`落代码 <bugId>`、`执行落代码 <bugId>`、`修复`、`执行修复`、`修复 <bugId>`、`执行修复 <bugId>`
- 单个 bug 方案待确认时，`落代码`、`执行落代码`、`修复` 或 `执行修复` 即可进入执行阶段；不必强制带 bugId
- 多 bug 并行、存在多个待确认方案、或上下文无法唯一确定 bug 时，必须带 bugId，例如 `修复 123456`
- 用户只回复“继续”“可以”“同意”等自然语言，不算执行授权；应提示用户回复 `落代码` 或 `修复`
- 如果用户不同意方案，继续和用户讨论并修改方案；每次形成新版方案后，都要重新总结并等待 `落代码`、`落代码 <bugId>`、`修复` 或 `修复 <bugId>`
- 多 bug 并行时，每个 bug 都必须分别收到对应的执行确认命令，不能用一个确认覆盖多个 bug
- 如果命令里的 `bugId` 与当前方案不一致，不能执行修复，必须要求用户确认正确 bug
- 用户确认修复后，必须严格按照已经确认的修复方案执行，不允许在实现阶段自行扩大范围、改换方案或增加未确认的处理逻辑
- 如果执行中发现任一目标分支的代码结构、业务逻辑、依赖版本、数据流或已有修复状态与已确认方案的前提不一致，必须立即停止该分支修复
- 停下后要把分支差异、影响、建议调整方案写入分析结论；如果用户要求维护 `BUG-<bugId>.md`，也写入该文件；随后向用户重新总结并等待新的 `落代码`、`落代码 <bugId>`、`修复` 或 `修复 <bugId>` 确认

### 4. 修复与验证

修复代码时按正常工程流程处理：

- 最小范围修改
- 默认不做本地编译和测试，修复完成后直接进入提交流程
- 只有用户明确要求编译、测试、自测、回归或指定验证命令时，才执行本地验证
- 无论是否执行本地验证，都要在 `验证记录` 里写明：执行了什么，或者为何按规则跳过

进入修复前要满足以下前提：

- 已进入该 bug 对应目标分支的独立 `worktree`
- 已完成需求对照，且需求口径支持 bug 结论
- 已能明确判断代码行为确实有问题
- 已向用户输出原因总结和修改方案，并收到 `落代码`、`执行落代码`、`落代码 <bugId>`、`执行落代码 <bugId>`、`修复`、`执行修复`、`修复 <bugId>`、`执行修复 <bugId>` 或兼容旧斜杠写法中符合上下文的一种
- 当前目标分支代码与已确认修复方案的前提一致；如发现分支差异，必须先重新确认方案

否则默认不改代码，转人工确认。

如果用户要求“修 bug”或“分析 bug”，默认目标是先推进到完成分析、形成方案并等待 `落代码`、`落代码 <bugId>`、`修复` 或 `修复 <bugId>`；收到符合上下文的执行确认命令后，才继续推进到可提交、可提 MR、可回写的状态，除非被真实阻塞。

如果已经收到符合上下文的执行确认命令、已经完成代码修复，且不存在待人工介入的阻塞项，默认视为用户已经授权继续推进提交流程：

- 直接提交 bug 分支
- 直接推送远端
- 直接创建 MR
- 直接把 MR 链接返回给用户
- 直接把禅道 bug 链接返回给用户

默认情况下，不要因为“还没本地编译/测试”而停下来。只有用户明确要求本地编译/测试时，才在提 MR 前执行；否则在 `验证记录` 和 MR 备注里写明“未执行本地编译/测试，按团队规则直接提 MR，交由 MR 流水线继续验证”。

禅道 bug 链接格式固定为：

```text
https://your-zentao.example.com/zentao/bug-view-<bugId>.html
```

例如：

```text
https://your-zentao.example.com/zentao/bug-view-123456.html
```

收到符合上下文的执行确认命令并完成代码修复后，不要再次追问“是否继续提 MR”或“是否现在提交”。只有在下面情况才允许停下来等用户确认：

- 需求口径或修复结论仍不确定
- 工作区冲突导致无法安全提交当前 bug 的独立变更
- 缺少远端权限、认证信息或 MR 必填参数，且无法从默认配置推断
- 用户明确要求“只修代码，不提交 MR”

如果用户、禅道备注、需求文档或新证据明确否定了前一版根因或修复方案，必须先整理 bug 分支历史，再继续推进：

- 已经产生的错误 commit 不能作为最终交付历史保留在 bug 分支上
- 尚未合并时，默认应从当前 bug 分支历史中去除错误 commit，不要以“错误 commit + revert commit”作为最终 MR 历史
- 如果错误 commit 已经推远端或已经创建 MR，默认目标仍然是整理干净历史后再更新 MR；需要在 bug 文件里记录“方案被否”和“历史整理”过程
- 只有在多人已经基于错误 commit 继续协作、改写历史会引入额外风险且当前无法自行消除时，才允许暂停并等待人工确认

### 5. 提交、推送、MR

代码和记录更新完成后：

- 提交当前 bug 分支
- 推送到远端
- 创建 MR
- 等待 MR review
- 等待 MR 合并

commit 信息必须以 `fix-[bugId]` 开头，并在后半段准确描述修改内容。

格式要求：

- 正确示例：`fix-207080 enforce required sku pagination params`
- 正确示例：`fix-207094 keep productName field when product is missing`
- 错误示例：`fix: bug 207080`
- 错误示例：`207080 fix`

当任务进入 MR 阶段时，必须使用本 skill 自带的 `scripts/create_mr.py`，不要手工拼 GitLab API 请求。

创建 MR 前先检查仓库上下文：确认当前在 git 仓库中，运行 `git status --short`、`git branch --show-current`、`git remote get-url origin` 记录源分支；源分支未推送到远端时先执行 `git push -u origin HEAD`。认证依赖环境变量 `GITLAB_TOKEN`，未设置时停止执行并告知用户如何设置，不要重试 API。脚本默认从 `origin` remote 推断 GitLab 地址和项目路径，也可通过 `GITLAB_URL` 环境变量、`--url`、`--project` 显式指定。

基本命令：

```bash
python scripts/create_mr.py \
  --source "<source-branch>" \
  --target "<target-branch>" \
  --title "<mr-title>" \
  --description "<text>" \
  --assignee "<gitlab-username>"
```

- `--draft` 创建草稿 MR（标题自动加 `Draft: `），`--remove-source` 合并后删除源分支
- 脚本会先查同 source/target 的打开中 MR，已存在则复用其链接，不重复创建
- 无法识别 GitLab URL 或项目路径时，提示用户显式提供 `--url` 和 `--project`
- API 返回分支不存在时，先确认分支已 push 到远端再重试
- API 返回用户不存在时，让用户确认 `--assignee` 用的是 GitLab 用户名而非中文名或显示名

创建 MR 时，指派人按下面顺序决定，不要省略：

- 用户显式指定的指派人
- 项目或上层 workflow 已提供的默认指派人
- 当前执行者自己

如果需要回退到“指派给自己”，应在调用 `scripts/create_mr.py` 前先解析当前执行者对应的 GitLab 用户名（可从 `git config user.email`、`git config user.name`、当前分支作者或项目约定推断），拿到后显式传 `--assignee`；不要因为缺少项目默认配置就创建一个没有指派人的 MR。确实无法解析到合法用户名时，停止并让用户补充。

创建 MR 后要返回源分支、目标分支、MR 标题和 MR 链接。

创建 MR 时，按 `系统环境` 对应的目标分支矩阵逐个创建，不要漏掉：

- `QA2`：只创建 `fix-<bugId>-dev` -> `develop`
- `uatregion`：创建 `fix-<bugId>-dev` -> `develop` 和 `fix-<bugId>-beta` -> `beta`
- `uatstable` / `huawei` / `PROD`：创建 `fix-<bugId>-dev` -> `develop`、`fix-<bugId>-beta` -> `beta`、`fix-<bugId>-rls` -> `release`

如果 bug 标题包含“私有云”，不要使用上面的 MR 目标分支矩阵。只为用户明确指定的私有云目标分支创建 MR：

- source branch：`fix-<bugId>-<branch-slug>`
- target branch：用户指定的真实分支名
- 多个私有云目标分支必须分别创建 MR

来源分支和目标分支必须严格配对：

- `develop` 只能使用 `fix-<bugId>-dev`
- `beta` 只能使用 `fix-<bugId>-beta`
- `release` 只能使用 `fix-<bugId>-rls`
- 私有云目标分支只能使用对应的 `fix-<bugId>-<branch-slug>`

MR 备注信息不能只写一句话或只放链接，必须做全面概述，至少覆盖：

- bug 背景与现象
- 需求对照结论
- 产生原因（根因分析）
- 解决方案（修改方案）
- 验证方式与结果，或说明“未执行本地编译/测试，按团队规则交由 MR 流水线验证”
- 影响范围
- 数据修复评估
- 防治措施
- MR 链接（如有多条，逐条列出）
- 风险与待回归项

创建 MR 只是进入待审阶段，不代表可以立即修改禅道状态。只有所有要求的 MR 都完成 review 且已经合并后，才允许进入禅道 resolve。

当前执行代理只能把 bug 状态推进到 `resolved`，不得直接关闭为 `closed`。`closed` 必须由测试/验证角色在回归通过后执行。

### 6. 禅道回写解决状态

只有在以下条件满足后，才执行禅道 `resolve-bug`：

- 如果用户要求维护本地 bug 文件，该文件已更新
- 代码已提交并推送
- 所有要求的 MR 都已创建，且链接可用
- 所有要求的 MR 都已完成 review
- 所有要求的 MR 都已合并到目标分支
- 当前操作目标是“标记已解决并回交测试验证”，不是“直接关闭 bug”

`resolution` 不是通用的 `fixed`。对你们这个禅道实例，必须使用当前实例允许的解决方案枚举值。

- 优先使用 `scripts/zentao_bug_api.py resolve-options <bugId>` 查看当前实例真实可选项
- 也可参考 `references/project_defaults.json` 中维护的 `zentao.resolve.resolution_options`
- 需要看每个解决方案的业务解释、废弃口径和使用边界时，读取 `references/resolution_guide.md`
- `resolve-bug --resolution` 支持传 code，也支持直接传中文标题；脚本会自动转成实际 code，但最终提交给禅道的一律是 `option.value`
- 默认由当前执行代理根据根因分析直接判定 `resolution` 并执行；如果用户后续觉得归类不对，再修正
- 只有当前 bug 确实无法判断该选哪一个解决方案时，才写进 `待确认与人工介入`，并暂停 resolve
- 明确禁止继续使用 `fixed`
- 当前执行代理的终态只允许是 `resolved`，不允许直接改成 `closed`
- 如果用户口头要求“关闭 bug”，默认按“回写 `resolved` 并交测试验证”理解；真正 `closed` 由测试角色处理

判定优先级：

- 先看需求文档是否支持 bug 结论；如果连“代码一定有问题”都不能确定，不要进入自动修复
- 先看根因归属，再选 `resolution`
- 如果当前无法稳定复现，优先选 `notrepro`
- 如果经需求和测试确认当前行为符合预期、属于业务理解偏差或误报，优先选 `misinformationsys`
- 如果是边界值、缺参、空值、缺数据、特殊租户/特殊状态/特殊流程分支漏处理，且不涉及需求变更，优先选 `specialscenariosnotcoveredbug`
- 如果是修复某个 BUG、迭代改动或回归评估不足诱发的新问题，优先选 `relatedbugissue`
- 如果明确是前端组件渲染问题，选 `frontassembly`
- 如果明确是前端页面业务逻辑问题，选 `frontbug`
- 如果明确是二方接口提供方业务变更，或二方接口规范/场景疏漏，选 `relatedmodulechanges`
- 如果明确是框架或公共服务问题，选 `frameworkorcommonservices`
- 如果明确是非核心业务模块老逻辑问题，选 `oldcodelogicerror`
- 如果明确是配置、部署、性能、兼容性、数据修复类问题，按对应枚举选择
- 如果是产品介入的小优化且本次已经解决并安排上线，选 `stroybug`；如果只是转需求或转内部 BUG 跟进，选 `willnotfix` 并备注编号
- 如果多类都说得通且缺少证据，或无法证明代码一定有问题，不要硬选，转 `待确认与人工介入`

解决备注必须包含这些段落标题，且标题不能省略：

- `分析过程：`
- `产生原因：`
- `解决方案：`
- `影响范围：`
- `数据修复：`
- `防治措施：`
- `MR：`

备注里的 `解决方案：` 段落是分析说明；禅道表单里的 `resolution` 是单独字段，两者不要混淆。备注段落标题仍要保留。

`数据修复：` 段落必须明确回答：请评估此问题影响的相关数据，是否需要执行修复（可找架构评估）。如果当前判断为“不需要”，也要写明依据；如果需要架构或他人参与，写清待跟进事项。

每个段落都必须满足两条格式要求：

- 每个段落开始前都要换行；从第二个段落起，前面要空一行再写下一段
- 标题后面必须同一行直接跟内容，不能写成标题单独一行、内容另起一行
- 每个段落都必须有实际内容，不能留空或只写标题

正确示例：

```text
分析过程：对照需求和现有代码后，确认问题出现在导入分页参数缺失场景。

产生原因：后端分页参数判空不完整，特殊请求路径未覆盖。

解决方案：补充分页参数判空并统一默认值处理。

影响范围：商品导入分页查询、相关列表加载场景。

数据修复：不需要修复，历史数据未落脏数据。

防治措施：补充分页缺参场景用例，并在后续同类接口排查默认值处理。

MR：https://gitlab.example.com/xxx/merge_requests/123
```

禅道回写使用本 skill 自带的 `scripts/zentao_bug_api.py resolve-bug ... --execute`。执行后要再做一次查询确认结果；如果用户要求维护 `BUG-<bugId>.md`，再把确认结果补回该文件。

确认禅道已回写为 `resolved` 后，必须清理本次为 bug 创建的本地 `worktree` 和本地修复分支：

- 先确认对应 `worktree` 没有未提交变更
- 对每个目标分支分别执行 `git worktree remove <worktree-path>`
- 再删除对应本地修复分支：`git branch -d fix-<bugId>-dev`、`git branch -d fix-<bugId>-beta`、`git branch -d fix-<bugId>-rls`
- 如果是私有云 bug，删除用户指定分支对应的 `git worktree remove ../<repo-name>-bug-<bugId>-<branch-slug>` 和 `git branch -d fix-<bugId>-<branch-slug>`
- 删除本地分支前，必须确认该分支提交已经通过 MR 合并到对应目标分支；如果 `git branch -d` 拒绝删除，不要直接使用 `-D`，先确认合并状态
- 不默认删除远端 source branch；除非用户明确要求，或 MR 创建/合并策略已自动删除远端源分支
- 如果 worktree 有未提交变更、分支未确认合并、或删除失败，必须把原因写入分析结论；如果用户要求维护 `BUG-<bugId>.md`，也写入 `待确认与人工介入` 或 `处理记录`

完成回写并回复用户时，必须同时返回：

- MR 链接
- 禅道 bug 链接

## Resources

- 项目定制入口：`references/project_defaults.json`
- 详细流程、备注模板、命令示例、已知 API 坑位：`references/workflow.md`
- 解决方案业务口径说明：`references/resolution_guide.md`
- 禅道 API CLI：`scripts/zentao_bug_api.py`
- GitLab MR 创建 CLI：`scripts/create_mr.py`（依赖 `GITLAB_TOKEN`，地址可从 remote 或 `GITLAB_URL` 推断）
- 迭代批量同步 CLI：`scripts/sync_sprint_bugs.py`
- 拉取单 bug / 批量同步的统一入口：`scripts/zentao_bug_sync.py`

优先读取 `references/project_defaults.json`。只有在需要完整流程细节、备注模板或 API 特殊约束时，再读取 `references/workflow.md`。
