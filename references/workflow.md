# 禅道 Bug 工作流参考

## 适用范围

这个 skill 面向 ZenTao 各项目仓库里的 bug 修复工作流，不再绑定某一个具体项目仓库。默认目录约定如下：

- `scripts/zentao_bug_api.py`
- `scripts/sync_sprint_bugs.py`
- `scripts/zentao_bug_sync.py`
- `sprint_bug/sprint-<id>/BUG-<bugId>.md`
- `sprint_bug/sprint-<id>/README.md`

当前工作区应当能找到 `sprint_bug/` 目录；该目录所在仓库就是本次 bug 的项目仓库。示例里的 `<repo-name>` 使用当前项目仓库目录名。

默认禅道地址：

```text
https://your-zentao.example.com/zentao/
```

项目级定制入口：

- `references/project_defaults.json`

使用这个 skill 时，先读这个文件，再执行后续流程。这里统一定义：

- worktree 强制规则
- 本地验证默认策略
- 结果回复格式
- Bug 分析流程
- Bug 分析注意点
- 需求文档优先级
- 系统环境到基线分支映射
- MR 指派规则
- 并行处理时的默认推理等级
- 不确定时的记录与人工介入规则

## 并行处理默认值

解决 bug 时，必须新开 `worktree`。如果用户还允许开子 agent，而又没有单独指定推理等级，默认按以下策略执行：

- 主线复杂决策：`xhigh`
- 并行子 agent：`high`

适用原则：

- 主线代理负责关键判断，不把关键归因、`resolution` 归类、是否 resolve 的最终判断下放
- 子 agent 负责独立 bug 的实现、测试、文档补充等可并行任务
- 如果用户显式给出别的推理等级，以用户指定为准

## 推荐执行顺序

### 1. 拉取 bug

单 bug：

```bash
python "<skill-dir>/scripts/zentao_bug_sync.py" \
  sync-bug 123456 \
  --repo-root <repo-root>/<repo-name> \
  --account "$ZENTAO_ACCOUNT" \
  --password "$ZENTAO_PASSWORD"
```

按迭代和负责人批量拉取：

```bash
python "<skill-dir>/scripts/zentao_bug_sync.py" \
  sync-sprint \
  --repo-root <repo-root>/<repo-name> \
  --project-id 12345 \
  --assigned-to "$ZENTAO_ASSIGNED_TO" \
  --account "$ZENTAO_ACCOUNT" \
  --password "$ZENTAO_PASSWORD"
```

如果不传 `--assigned-to`，默认按 `ZENTAO_ASSIGNED_TO`、`ZENTAO_ACCOUNT`、`references/project_defaults.json` 里的 `zentao.default_assigned_to` 顺序取值。`zentao.default_assigned_to` 只作为最后兜底配置，不要写死到流程里。

说明：

- `sync-bug` 只会生成或更新单个 `BUG-<bugId>.md`，默认不重建迭代 `README.md`
- `sync-sprint` 会复用仓库现有脚本，刷新迭代维度的 bug 文件和 `README.md`
- 默认只使用禅道 API，不再使用 CSV
- 同步后会把形如 `/zentao/file-read-123456.png` 的图片路径展开成完整 URL，便于直接访问
- 同步后会在单 bug 文件中补 `分支建议` 和 `待确认与人工介入` 区块
- 如果 bug 描述里带图片，后续分析时必须实际打开图片查看内容；图片属于一手证据，不能只依赖标题、文字描述或图片 URL

### 2. 建分支

每个 bug 的每个目标分支都必须新开独立 `worktree`。不要在主工作区直接修 bug，也不要复用其他 bug 的 `worktree`。

如果 bug 标题包含“私有云”，不要使用本节下面的 `系统环境` 到 `develop` / `beta` / `release` 映射。必须先询问用户要修改和提审的真实分支名；未得到明确分支名前，不创建修复分支、不创建 worktree、不改代码。

私有云 bug 确认分支后的规则：

- 基线分支和 MR 目标分支都是用户指定的真实分支名
- 修复分支命名为 `fix-<bugId>-<branch-slug>`，`<branch-slug>` 由用户指定分支名规范化得到（把 `/` 等非字母数字字符替换为 `-`）
- worktree 路径为 `../<repo-name>-bug-<bugId>-<branch-slug>`
- 如果用户指定多个私有云目标分支，每个目标分支都要分别创建修复分支、worktree、提交和 MR

示例：

```bash
git fetch origin private/cloud-tenant-a
git branch fix-123456-private-cloud-tenant-a origin/private/cloud-tenant-a
git worktree add ../<repo-name>-bug-123456-private-cloud-tenant-a fix-123456-private-cloud-tenant-a
```

推荐顺序：

1. `git fetch origin <base-branch>`
2. `git branch fix-<bugId>-<target> origin/<base-branch>`
3. `git worktree add ../<repo-name>-bug-<bugId>-<target> fix-<bugId>-<target>`
4. 进入对应 `worktree` 再继续分析、改代码、测试、提交

示例：

```bash
git fetch origin <base-branch>
git branch fix-123456-dev origin/<base-branch>
git worktree add ../<repo-name>-bug-123456-dev fix-123456-dev
```

规则：

- 基线分支由 bug 的 `系统环境` 决定：
- `QA2` -> `develop`
  - `uatregion` -> `beta`
  - `uatstable` -> `release`
  - `huawei` -> `release`
  - `PROD` -> `release`
- MR 目标分支由 bug 的 `系统环境` 决定：
  - `QA2` -> `develop`
  - `uatregion` -> `develop`、`beta`
  - `uatstable` -> `develop`、`beta`、`release`
  - `huawei` -> `develop`、`beta`、`release`
  - `PROD` -> `develop`、`beta`、`release`
- 如果 `系统环境` 不在映射里，不要猜，先在 `待确认与人工介入` 标记 `待人工介入`
- 一个 bug 一个分支
- 一个 bug 的一个目标分支一个 worktree
- 跨 develop、beta、release 执行同一方案时，必须先确认目标分支代码与已确认方案的前提一致；如果存在差异，不要自行改方案，先记录并让用户重新确认
- 如果工作区有与当前任务冲突的未提交变更，先停下来确认，不要硬切分支或重置

### 3. 分析与记录

bug 的分析过程必须先落本地文件，再继续代码修复。

本地记录最少要维护这些区块：

- `处理记录`
- `根因分析`
- `修复方案`
- `数据修复评估`
- `验证记录`
- `待确认与人工介入`

分析原则：

- 不要直接相信 bug 单标题或描述
- 需求文档、关联需求、原型、故事卡优先级高于 bug 单描述
- 只有当需求口径和复现证据都支持“当前代码行为错误”时，才允许改代码
- 如果需求缺失、需求冲突、或无法证明代码一定有问题，必须停下来走人工确认

默认分析过程与注意点以 `references/project_defaults.json` 为准。

如果需要更新团队对 bug 分析的要求，优先改这个文件，不要把临时口径散落到多个文档里。

建议在 `处理记录` 中按时间追加：

- 已完成需求文档对照
- 已判定 bug 是否真实存在
- 已复现
- 已定位根因
- 已向用户总结原因和修改方案
- 已收到符合上下文的执行确认命令
- 已完成修复
- 已记录本地验证执行情况或跳过原因
- 已创建 MR
- 已回写禅道

分析时先确认：

- 需求文档、原型、故事卡或关联需求怎么定义这个行为
- 当前环境是否还能复现
- 禅道描述、截图和当前代码行为是否真的指向同一个问题
- 当前行为是否其实符合预期
- 如果禅道 bug 里有图片，必须先打开图片，把图片内容作为一手证据，再判断报错文案、触发路径和影响范围
- 必须补一条数据修复评估：评估此问题影响的相关数据是否需要执行修复；如需架构参与，也要记录结论、责任人和下一步

如果最终判断“问题不存在”或“当前无法稳定复现”：

- 在本地 bug 文件里记录判定依据
- 不再按代码缺陷继续推进修复
- 禅道 `resolution` 选 `notrepro`（`无法重现`）

如果有任何不确定项，必须同时更新 `待确认与人工介入`：

- `当前状态：待人工介入`
- 记录不确定点
- 说明为什么不能继续自动推进
- 说明需要人工补什么信息或决策
- 特别是以下场景必须人工确认：
  - 找不到需求文档或原型
  - 需求文档与 bug 结论冲突
  - 代码当前行为是否错误无法得到确定结论

#### 方案确认与执行口令

用户最初要求“修 bug”“处理这个 bug”“解决 bug”，只代表进入 bug 分析与解决流程，不代表授权开始代码修改。

当已经获取到足够信息，并能形成可执行方案时，必须先停止在方案确认阶段，向用户输出：

- `原因总结`
- `修改方案`
- `影响范围`
- `数据修复评估`
- `验证计划`
- `风险与回归点`

同时要把同一份方案摘要写入 `BUG-<bugId>.md` 的对应区块。

输出方案后，必须提示用户：

```text
如确认执行，单 bug 场景请回复：修复
多 bug 或上下文不明确时请回复：修复 <bugId>
```

只有收到符合当前上下文的执行确认命令后，才允许进入执行阶段：

```text
修复
修复 123456
```

门禁规则：

- 允许的执行确认命令不带 `/`，仅为 `修复`、`执行修复`、`修复 <bugId>`、`执行修复 <bugId>`
- 单个 bug 方案待确认时，`修复` 或 `执行修复` 即可执行，不强制带 bugId
- 多 bug 并行、存在多个待确认方案、或上下文无法唯一确定 bug 时，必须带 bugId，例如 `修复 123456`
- 用户回复“继续”“可以”“同意”等自然语言，不算执行授权；应提示用户回复 `修复`
- 未收到命令前，只能继续读取证据、回答问题、修订方案、更新本地 BUG 文件；不能修改业务代码、提交、推送、创建 MR 或回写禅道
- 如果用户不同意方案，继续对话修改方案；形成新版方案后重新总结，并继续等待 `修复` 或 `修复 <bugId>`
- 多 bug 并行时，每个 bug 都必须分别收到对应的执行确认命令，不能用一个确认覆盖多个 bug
- 如果命令中的 `bugId` 与当前方案不一致，不能执行修复，必须要求用户确认正确 bug
- 用户确认修复后，必须严格按照已经确认的修复方案执行，不允许在实现阶段自行扩大范围、改换方案或增加未确认的处理逻辑
- 如果执行中发现任一目标分支的代码结构、业务逻辑、依赖版本、数据流或已有修复状态与已确认方案前提不一致，必须立即停止该分支修复
- 停下后要把分支差异、影响、建议调整方案写入 `BUG-<bugId>.md`，向用户重新总结并等待新的 `修复` 或 `修复 <bugId>` 确认

### 4. 修复与验证

修复后至少要记录：

- 修改了什么代码
- 为什么这样改
- 是否执行了本地编译/测试；如果未执行，写明“按团队规则直接提 MR，交由 MR 流水线验证”
- 如果用户明确要求本地验证，再记录跑了哪些测试或验证命令
- 如果执行了本地验证，记录结果和失败信息
- 还有哪些待测试回归项

进入修复前必须满足：

- 已进入该 bug 对应目标分支的独立 `worktree`
- 已完成需求对照
- 已能明确证明当前代码行为与需求不符
- 已向用户总结原因和修改方案
- 已收到符合当前上下文的执行确认命令
- 当前目标分支代码与已确认修复方案的前提一致；如发现分支差异，必须先重新确认方案

否则默认不修改代码。

默认规则：

- Bug 修复完成后，不做本地编译和测试，直接提交、推送并创建 MR
- 只有用户明确要求编译、测试、自测、回归或指定验证命令时，才做本地验证
- 即使跳过本地验证，也必须在 `验证记录` 和 MR 备注里写明跳过原因

### 5. 提交、推送、MR

完成修复后：

```bash
git add <files>
git commit -m "fix-123456 <change summary>"
git push -u origin fix-<bugId>-dev
```

commit 规则：

- commit message 必须以 `fix-[bugId]` 开头
- 后面紧跟本次修改的真实内容摘要
- 不要只写 `fix`、`bugfix`、`修复问题`
- 如果同一 bug 有多笔提交，也都必须保持这个前缀

创建 MR 时必须使用本 skill 自带的 `scripts/create_mr.py`，不要手工拼 GitLab API 请求。

创建 MR 前先检查仓库上下文：`git status --short`、`git branch --show-current`、`git remote get-url origin`，确认当前在 git 仓库中并记录源分支；源分支未推送到远端时先执行 `git push -u origin HEAD`。认证依赖环境变量 `GITLAB_TOKEN`，未设置时停止并告知用户设置方法，不要重试 API。脚本默认从 `origin` remote 推断 GitLab 地址和项目路径，也可通过 `GITLAB_URL` 环境变量、`--url`、`--project` 显式指定。

```bash
python scripts/create_mr.py \
  --source "<source-branch>" \
  --target "<target-branch>" \
  --title "<mr-title>" \
  --description "<text>" \
  --assignee "<gitlab-username>"
```

- `--draft` 创建草稿 MR，`--remove-source` 合并后删除源分支
- 脚本会先查同 source/target 的打开中 MR，已存在则复用其链接，不重复创建
- 无法识别 GitLab URL 或项目路径时，提示用户显式提供 `--url` 和 `--project`
- API 返回分支不存在时，先确认分支已 push 到远端再重试
- API 返回用户不存在时，让用户确认 `--assignee` 用的是 GitLab 用户名

创建 MR 时，指派顺序固定为：用户显式指定 > 当前执行者自己。需要指派给自己时，先从 `git config user.email`、`git config user.name`、当前分支作者或项目约定解析 GitLab 用户名，显式传 `--assignee`；确实无法解析时停止并让用户补充。创建后返回源分支、目标分支、MR 标题和 MR 链接。

MR 备注必须写成完整概述，不能只留标题或链接。建议至少包含：

- 背景：bug 现象与影响接口/页面
- 需求对照：需求如何定义该行为
- 根因：为什么会出现这个问题
- 修改内容：改了哪些模块/逻辑
- 验证：如果跑了本地验证，写命令和结果；如果没跑，写“未执行本地编译/测试，按团队规则交由 MR 流水线验证”
- 影响范围：哪些场景受影响，哪些场景保持不变
- 风险与回归建议：需要重点关注什么

创建 MR 后不要立刻 resolve bug。标准顺序是：

- 按目标分支矩阵创建所有必需的 MR
- 如果标题包含“私有云”，不要按目标分支矩阵创建 MR，只为用户指定的私有云目标分支创建 MR
- 等待所有 MR review
- 所有 MR 合并到各自目标分支
- 再回写禅道状态为已解决
- 已解决后回交测试验证，不允许由研发/执行代理直接关闭 bug
- 回复用户时同时返回 MR 链接和禅道 bug 链接

### 6. 禅道标记解决

在 resolve 之前，必须保证：

- 本地 `BUG-<bugId>.md` 已经补齐分析和修复记录
- 所有必需的 MR 已创建并拿到可访问链接
- 所有必需的 MR 已完成 review
- 所有必需的 MR 已经合并到各自目标分支
- 禅道备注内容已经先写入本地文件
- 当前只准备把 bug 推进到 `resolved`，关闭动作留给测试/验证角色

#### 必填备注模板

```text
分析过程：...

产生原因：...

解决方案：...

影响范围：...

数据修复：请评估此问题影响的相关数据，是否需要执行修复（可找架构评估）。

防治措施：...

MR：https://gitlab.example.com/...
```

规则：

- 七个段落标题都必须保留
- 每个段落开始前都要换行；从第二个段落起，前面要空一行再写下一段
- 每个段落标题后必须同一行直接写内容，不能另起一行再写
- 每个段落都必须有实际内容，不能空着
- `解决方案` 按需填写，但标题不要删
- `数据修复` 不能省略，必须明确写“需要修复 / 不需要修复 / 需架构评估后确认”及依据
- `MR` 必须填实际链接
- 本地文件里的备注内容与禅道回写内容要一致
- 如果 `待确认与人工介入` 仍是 `待人工介入`，不要执行 resolve
- 如果任一必需 MR 还在待 review、待修改、待合并，不能执行 resolve
- 禅道表单的 `resolution` 不能再写 `fixed`；必须使用当前实例允许的解决方案 code
- 命令行里可以临时传中文标题辅助输入，但脚本最终 POST 给禅道的必须是 `<option value='...'>` 里的 value
- 默认由当前执行代理按根因直接判定 `resolution`；只有证据不足时才中止并等待人工介入
- 当前执行代理只能回写 `resolved`，不能直接回写或推动 `closed`
- bug `closed` 必须由测试/验证角色在回归通过后执行；如果用户说“关闭 bug”，默认理解为“回写已解决并交测试验证”

#### resolve 命令示例

先查看当前 bug 的可选解决方案：

```bash
python "<skill-dir>/scripts/zentao_bug_api.py" \
  --account "$ZENTAO_ACCOUNT" \
  --password "$ZENTAO_PASSWORD" \
  resolve-options 123456
```

再执行 resolve。`--resolution` 可以传 code，也可以直接传中文标题：

```bash
python "<skill-dir>/scripts/zentao_bug_api.py" \
  --account "$ZENTAO_ACCOUNT" \
  --password "$ZENTAO_PASSWORD" \
  resolve-bug 123456 \
  --resolution relatedbugissue \
  --resolved-build trunk \
  --assigned-to <assignee> \
  --comment "$(cat /tmp/resolve-note.txt)" \
  --execute
```

执行后至少再做一次回查：

```bash
python "<skill-dir>/scripts/zentao_bug_api.py" \
  --account "$ZENTAO_ACCOUNT" \
  --password "$ZENTAO_PASSWORD" \
  resolve-form 123456
```

或重新拉取当前迭代指定人的 bug 列表，确认目标 bug 已经移出待处理列表。

#### 解决后清理 worktree 与本地分支

确认禅道已回写为 `resolved` 后，必须清理本次为 bug 创建的本地 `worktree` 和本地修复分支，避免后续 bug 误复用旧工作区。

清理顺序：

1. 确认对应 `worktree` 没有未提交变更
2. 确认对应修复分支提交已经通过 MR 合并到目标分支
3. 删除本地 `worktree`
4. 删除本地修复分支

示例：

```bash
git fetch origin develop beta release

git -C ../<repo-name>-bug-123456-dev status --short
git merge-base --is-ancestor fix-123456-dev origin/develop
git worktree remove ../<repo-name>-bug-123456-dev
git branch -d fix-123456-dev
```

如果同一个 bug 创建了 `dev`、`beta`、`rls` 多个 worktree 和分支，要分别按目标分支执行：

```bash
git -C ../<repo-name>-bug-123456-beta status --short
git merge-base --is-ancestor fix-123456-beta origin/beta
git worktree remove ../<repo-name>-bug-123456-beta
git branch -d fix-123456-beta

git -C ../<repo-name>-bug-123456-rls status --short
git merge-base --is-ancestor fix-123456-rls origin/release
git worktree remove ../<repo-name>-bug-123456-rls
git branch -d fix-123456-rls
```

如果是私有云 bug，按用户指定分支对应的 `<branch-slug>` 清理：

```bash
git -C ../<repo-name>-bug-123456-private-cloud-tenant-a status --short
git merge-base --is-ancestor fix-123456-private-cloud-tenant-a origin/private/cloud-tenant-a
git worktree remove ../<repo-name>-bug-123456-private-cloud-tenant-a
git branch -d fix-123456-private-cloud-tenant-a
```

安全规则：

- 如果 `status --short` 有输出，先处理或记录未提交变更，不要直接删 worktree
- 如果 `merge-base --is-ancestor` 失败，说明尚未确认修复分支已进入目标分支，不要删本地分支
- 如果 `git branch -d` 拒绝删除，不要直接使用 `-D`，先确认合并状态
- 不默认删除远端 source branch；除非用户明确要求，或 MR 创建/合并策略已自动删除远端源分支
- 清理失败或存在不确定性时，把原因写入 `BUG-<bugId>.md` 的 `处理记录` 或 `待确认与人工介入`

完成后回复用户时，除了 MR 链接，还必须返回对应禅道 bug 链接。链接格式固定为：

```text
https://your-zentao.example.com/zentao/bug-view-<bugId>.html
```

示例：

```text
https://your-zentao.example.com/zentao/bug-view-123456.html
```

## 已知 API 坑位

### 1. resolve-bug 不要传 `bugID`

你们当前禅道实例在 `bug-resolve-<id>.json` 场景下，如果表单里带 `bugID`，会报：

```text
Unknown column 'bugID'
```

因此 resolve 表单只传这些业务字段：

- `resolution`
- `resolvedBuild`
- `resolvedDate`
- `assignedTo`
- `comment`
- 以及按需的 `buildProject`、`buildName`、`createBuild`、`duplicateBug`

### 1.1 `resolution` 必须使用实例真实枚举

你们当前实例的“解决方案”并不是标准 ZenTao 那组 `fixed/bydesign/...`。

- 不要再把 `fixed` 当默认值
- 优先通过 `resolve-options <bugId>` 实时读取当前实例的下拉项
- 需要看各个解决方案的业务口径、是否监控、废弃状态和使用边界时，读取 `references/resolution_guide.md`
- 常用值示例：
  - `relatedbugissue` -> `代码逻辑-BUG逃逸`
  - `frontassembly` -> `代码逻辑-前端组件`
  - `frontbug` -> `代码逻辑-前端业务逻辑`
  - `processnotfollowed` -> `流程未遵守`
  - `assignmentproblemdev` -> `配置调整(研发)`
  - `assignmentproblem` -> `配置调整(运维)`
  - `deploymentproblem` -> `部署调整`
  - `performance` -> `性能问题`
  - `indeterminable` -> `不可判定`

如果不确定选项归类，不要硬 resolve，先记录到本地 bug 文件并等待人工确认。

### 1.2 默认判定规则

默认不逐条向用户请示，由当前执行代理直接按根因选择 `resolution`：

- 先判断需求是否支持 bug 结论；如果连“代码一定有问题”都不能确定，转人工确认，不进入自动修复
- 当前无法稳定复现：`notrepro`
- 确认当前实现符合预期、属于误报或业务理解问题：`misinformationsys`
- 边界条件、缺参、空值、特殊场景未覆盖，且不涉及需求新增：`specialscenariosnotcoveredbug`
- 因修复某个 BUG、迭代改动或回归评估不足诱发的新问题：`relatedbugissue`
- 前端组件/渲染层：`frontassembly`
- 前端页面业务逻辑：`frontbug`
- 二方接口提供方业务变更，或二方接口规范/场景疏漏：`relatedmodulechanges`
- 框架、公共服务异常：`frameworkorcommonservices`
- 非核心业务模块老逻辑问题：`oldcodelogicerror`
- 配置问题：
  - 研发侧：`assignmentproblemdev`
  - 运维侧：`assignmentproblem`
- 部署问题：`deploymentproblem`
- 性能问题：`performance`
- 兼容性问题：`incompatibility`
- 已解决并安排上线的轻量优化：`stroybug`
- 转需求、已有需求池、内部 BUG 或长期跟进：`willnotfix`，并备注对应编号
- 数据修复类：按 `historydata`、`repairunrigorous`、`unknowncause`、`datafixcustomer` 细分
- 现有口径都无法准确概括，且需要架构/高程继续分析：`indeterminable`

如果多个选项都勉强能解释，或需求证据不足以证明代码一定有问题，不要拍脑袋，写入 `待确认与人工介入`。

### 2. resolve 接口可能返回 HTML

当前实例可能返回 HTML 而不是 JSON：

- HTML 且不包含 `ERROR:`，按成功处理
- HTML 包含 `ERROR:`，按失败处理

不要因为返回体不是 JSON 就立刻判定 resolve 失败，要结合后续回查确认。

### 3. bug 描述中的图片路径可能是相对地址

例如：

```text
/zentao/file-read-123456.png
```

应按禅道实例地址展开成：

```text
https://your-zentao.example.com/zentao/file-read-123456.png
```

分析 bug 时不要忽略图片，尤其是重现截图、报错文案和接口返回截图。

## 常用 Skill 脚本

登录验证：

```bash
python "<skill-dir>/scripts/zentao_bug_api.py login
```

查看某人某迭代下的 bug 摘要：

```bash
python "<skill-dir>/scripts/zentao_bug_api.py project-bugs 12345 \
  --assigned-to "$ZENTAO_ASSIGNED_TO" \
  --brief
```

读取 resolve 页数据：

```bash
python "<skill-dir>/scripts/zentao_bug_api.py resolve-form 123456
```
