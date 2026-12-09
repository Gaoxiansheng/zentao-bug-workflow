#!/usr/bin/env python3

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import html
import json
import os
from pathlib import Path
import re
from typing import Any

from zentao_bug_api import (
    DEFAULT_BASE_URL,
    ZenTaoBugApiClient,
    fetch_bug_view,
    fetch_project_bug_page,
    fetch_user_bug_ids,
)


BLANK_VALUE = "未填写"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_PROJECT_DEFAULTS = SCRIPT_DIR.parent / "references" / "project_defaults.json"

SEVERITY_LABELS = {
    "1": "致命",
    "2": "严重",
    "3": "一般",
    "4": "提示",
}

STATUS_LABELS = {
    "active": "激活",
    "closed": "已关闭",
    "resolved": "已解决",
}

TYPE_LABELS = {
    "codeerror": "代码错误",
    "config": "配置相关",
    "install": "安装部署",
    "security": "安全相关",
    "performance": "性能问题",
    "standard": "标准规范",
    "automation": "测试脚本",
    "designdefect": "设计缺陷",
    "others": "其他",
}

DEFAULT_RESOLUTION_LABELS = {
    "duplicate": "重复Bug",
    "notrepro": "无法重现",
    "willnotfix": "已有需求跟进",
    "processnotfollowed": "流程未遵守",
    "relatedbugissue": "代码逻辑-BUG逃逸",
    "relatedmodulechanges": "代码逻辑-二方接口相关",
    "specialscenariosnotcoveredbug": "代码逻辑-特殊场景未覆盖",
    "frameworkorcommonservices": "代码逻辑-框架、公共服务",
    "oldcodelogicerror": "代码逻辑-非核心业务模块",
    "frontassembly": "代码逻辑-前端组件",
    "frontbug": "代码逻辑-前端业务逻辑",
    "stroybug": "轻量需求",
    "indeterminable": "不可判定",
    "uimiss": "前端布局样式",
    "assignmentproblemdev": "配置调整(研发)",
    "performance": "性能问题",
    "incompatibility": "兼容性问题",
    "historydata": "数据修复-功能升级历史数据",
    "repairunrigorous": "数据修复-修复不严谨",
    "unknowncause": "数据修复-产生原因暂不明（需跟进）",
    "misinformationsys": "误报-理解问题",
    "datafixcustomer": "数据修复-单客户（已彻底解决）",
    "deploymentproblem": "部署调整",
    "assignmentproblem": "配置调整(运维)",
    "fixed": "fixed（旧值，当前实例禁止继续使用）",
}

CONFIRMED_LABELS = {
    "0": "未确认",
    "1": "已确认",
}


def load_resolution_labels() -> dict[str, str]:
    if not DEFAULT_PROJECT_DEFAULTS.is_file():
        return DEFAULT_RESOLUTION_LABELS

    try:
        with DEFAULT_PROJECT_DEFAULTS.open("r", encoding="utf-8") as handle:
            defaults = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return DEFAULT_RESOLUTION_LABELS

    zentao = defaults.get("zentao", {})
    if not isinstance(zentao, dict):
        return DEFAULT_RESOLUTION_LABELS

    resolve = zentao.get("resolve", {})
    if not isinstance(resolve, dict):
        return DEFAULT_RESOLUTION_LABELS

    options = resolve.get("resolution_options", {})
    if not isinstance(options, dict) or not options:
        return DEFAULT_RESOLUTION_LABELS

    labels = {str(key): str(value) for key, value in options.items() if str(key).strip()}
    labels.setdefault("fixed", DEFAULT_RESOLUTION_LABELS["fixed"])
    return labels


RESOLUTION_LABELS = load_resolution_labels()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sync sprint bug tracking files from ZenTao API."
    )
    parser.add_argument(
        "--repo-root",
        help="Repository root. Defaults to the nearest parent containing sprint_bug.",
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("ZENTAO_BASE_URL", DEFAULT_BASE_URL),
        help="ZenTao base URL, must include the deployment path.",
    )
    parser.add_argument(
        "--account",
        default=os.getenv("ZENTAO_ACCOUNT"),
        help="ZenTao account. Defaults to $ZENTAO_ACCOUNT.",
    )
    parser.add_argument(
        "--password",
        default=os.getenv("ZENTAO_PASSWORD"),
        help="ZenTao password. Defaults to $ZENTAO_PASSWORD.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="HTTP timeout in seconds. Default: 30.",
    )
    parser.add_argument("--project-id", required=True, help="ZenTao project/sprint ID, for example: 12345")
    parser.add_argument(
        "--assigned-to",
        required=True,
        help="Assignee account used to filter bugs, for example: <account>",
    )
    parser.add_argument("--sprint-id", help="Target sprint folder name. Defaults to sprint-<project-id>.")
    parser.add_argument("--sprint-name", help="Optional sprint display name.")
    parser.add_argument(
        "--output-root",
        help="Optional output root. Defaults to <repo>/sprint_bug.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing bug files. Disabled by default to preserve manual notes.",
    )
    return parser.parse_args()


def find_repo_root(explicit_root: str | None) -> Path:
    candidates: list[Path] = []
    if explicit_root:
        candidates.append(Path(explicit_root).expanduser().resolve())
    else:
        current = Path.cwd().resolve()
        candidates.extend([current, *current.parents])

    for candidate in candidates:
        if (candidate / "sprint_bug").is_dir():
            return candidate

    raise FileNotFoundError(
        "cannot locate repo root containing sprint_bug; pass --repo-root explicitly"
    )


def clean_scalar(value: str | None) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", value.replace("\ufeff", "").strip())


def normalize_text(value: str | None) -> str:
    text = clean_scalar(value)
    return text or BLANK_VALUE


def strip_bug_prefix(title: str) -> str:
    return re.sub(r"^【[^】]+】", "", clean_scalar(title)).strip()


def extract_interface_name(title: str) -> str:
    plain_title = strip_bug_prefix(title)
    return plain_title.split("：", 1)[0].strip() if "：" in plain_title else plain_title


def normalize_date(value: str | None) -> str:
    text = clean_scalar(value)
    if not text or text in {"0000-00-00", "0000-00-00 00:00:00"}:
        return BLANK_VALUE
    return text


def map_value(value: str | None, mapping: dict[str, str]) -> str:
    text = clean_scalar(value)
    if not text or text in {"0", "0000-00-00", "0000-00-00 00:00:00"}:
        return BLANK_VALUE
    return mapping.get(text, text)


def account_name(account: str | None, users: dict[str, str]) -> str:
    text = clean_scalar(account)
    if not text or text == "0":
        return BLANK_VALUE
    return clean_scalar(users.get(text, text))


def build_name(build_id: str | None, builds: dict[str, str]) -> str:
    text = clean_scalar(build_id)
    if not text or text == "0":
        return BLANK_VALUE
    return clean_scalar(builds.get(text, text))


def story_label(bug: dict[str, Any]) -> str:
    story_id = clean_scalar(str(bug.get("story", "")))
    story_title = clean_scalar(bug.get("storyTitle"))
    if not story_id or story_id == "0":
        return BLANK_VALUE
    if story_title:
        return f"{story_title}(#{story_id})"
    return story_id


def task_label(bug: dict[str, Any]) -> str:
    task_id = clean_scalar(str(bug.get("task", "")))
    task_name = clean_scalar(bug.get("taskName"))
    if not task_id or task_id == "0":
        return BLANK_VALUE
    if task_name:
        return f"{task_name}(#{task_id})"
    return task_id


def duplicate_bug_label(value: str | None) -> str:
    text = clean_scalar(value)
    if not text or text == "0":
        return BLANK_VALUE
    return text


def attachment_label(files: Any) -> str:
    if isinstance(files, list) and files:
        names = [clean_scalar(str(file_item.get("title") or file_item.get("pathname") or file_item.get("id"))) for file_item in files if isinstance(file_item, dict)]
        names = [name for name in names if name]
        return ", ".join(names) if names else str(len(files))
    return BLANK_VALUE


def html_to_text(raw_html: str | None) -> str:
    if not raw_html:
        return "（禅道未提供）"

    text = raw_html.replace("\r", "")
    text = re.sub(
        r"<img[^>]*src=\"([^\"]+)\"[^>]*>",
        lambda match: f"\n[图片] {match.group(1)}\n",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(p|div|li|tr|h[1-6])>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text).replace("\xa0", " ")

    lines = [line.strip() for line in text.split("\n")]
    cleaned: list[str] = []
    last_blank = False
    for line in lines:
        if not line:
            if cleaned and not last_blank:
                cleaned.append("")
            last_blank = True
            continue
        cleaned.append(line)
        last_blank = False

    result = "\n".join(cleaned).strip()
    return result or "（禅道未提供）"


def infer_analysis(title: str) -> tuple[str, str, str, str]:
    plain_title = strip_bug_prefix(title)

    rules: list[tuple[list[str], tuple[str, str, str, str]]] = [
        (
            ["唯一性校验"],
            (
                "唯一性/幂等控制",
                "疑似缺少 tradeNo、bankSeqNo 等业务唯一键校验，需优先确认数据库约束、保存前查重与重复提交流程。",
                "排查创建/确认收款 Service 的查重逻辑、Repository 查询条件，以及是否存在唯一索引或幂等锁。",
                "修复时要同时考虑并发重复提交场景，避免只做单线程内存判断。",
            ),
        ),
        (
            ["不应该再确认收款成功", "已作废"],
            (
                "状态机/业务前置校验",
                "订单或权益状态的前置判断可能缺失，导致已作废场景仍继续执行确认收款并生效权益。",
                "排查财务确认收款入口的状态校验、事务边界、权益生效逻辑，以及状态流转图是否落实到代码。",
                "修复时需核对是否已经有补偿或幂等逻辑，避免只挡住接口却没有处理历史脏数据。",
            ),
        ),
        (
            ["生成了3个增购项"],
            (
                "集合装配/默认值复制异常",
                "疑似增购项列表在 DTO 转换、默认模板填充或循环装配时被重复复制。",
                "排查请求 DTO 到领域对象的映射代码、默认增购项构造逻辑，以及循环中新建对象/复用对象的处理。",
                "修复后要补充单项、多项、空项三类回归用例，避免集合长度再次异常。",
            ),
        ),
        (
            ["所有的Work100权益"],
            (
                "聚合查询范围不完整",
                "查询条件或聚合逻辑可能只命中了部分权益记录，没有覆盖公司下全部 Work100 权益数据。",
                "排查权益快照查询的 where 条件、聚合维度、租户/产品过滤逻辑，以及分页或去重处理。",
                "修复时要核对查询性能和去重策略，防止补全数据后出现重复返回。",
            ),
        ),
        (
            ["没有返回", "返回缺少", "返回值显示不对"],
            (
                "接口响应字段映射",
                "接口出参与需求或文档不一致，可能是查询 SQL 未取字段、Assembler 未映射，或 VO 字段命名不一致。",
                "排查查询 SQL/Mapper、领域对象到 VO 的转换器、Feign/DTO 定义，以及接口文档字段契约。",
                "修复时要同步核对列表和详情两个视图，避免只补单个接口字段。",
            ),
        ),
        (
            ["返回了全部", "返回了空", "来源输入"],
            (
                "查询条件拼装/枚举映射",
                "筛选条件可能没有进入查询语句，或前端枚举值与后端枚举/数据库值映射不一致。",
                "排查查询条件构建器、枚举转换逻辑、SQL where 条件及默认值分支。",
                "修复时注意兼容空值、非法值和大小写差异，避免影响已有查询结果。",
            ),
        ),
        (
            ["必填", "超出最大限制", "传空", "负数"],
            (
                "参数校验/边界处理",
                "接口参数校验或边界保护可能缺失，需确认 DTO 注解、空值处理、分页上限与数值范围守卫是否齐全。",
                "排查 Controller 入参 DTO、JSR-303 校验、Service 前置 guard，以及统一异常返回逻辑。",
                "修复时要对齐错误码和提示文案，并确认空字符串、null、缺参三种输入的处理差异。",
            ),
        ),
    ]

    for keywords, analysis in rules:
        if any(keyword in plain_title for keyword in keywords):
            return analysis

    return (
        "通用代码错误",
        "标题不足以直接判定根因，建议从接口 Controller -> Service -> Repository -> 响应组装链路逐步排查。",
        "优先复现后比对请求参数、数据库结果与最终响应，缩小问题范围。",
        "需要补齐复现用例和回归用例，避免修复范围判断失真。",
    )


def render_bug_markdown(
    *,
    bug: dict[str, Any],
    bug_view: dict[str, Any],
    sprint_id: str,
    sprint_name: str,
    sync_date: str,
    source_query: str,
    users: dict[str, str],
    build_pairs: dict[str, str],
    base_url: str,
) -> str:
    title = strip_bug_prefix(str(bug.get("title", "")))
    interface_name = extract_interface_name(str(bug.get("title", "")))
    category, judgment, entry, risk = infer_analysis(str(bug.get("title", "")))
    bug_id = normalize_text(str(bug.get("id", "")))
    module_name = normalize_text((bug_view.get("bugModule") or {}).get("name"))
    product_name = normalize_text(bug_view.get("productName"))
    zentao_bug_url = f"{base_url.rstrip('/')}/bug-view-{bug_id}.html"
    pipe_esc = "\\|"
    title_escaped = title.replace("|", pipe_esc)
    sprint_name_escaped = sprint_name.replace("|", pipe_esc)
    product_name_escaped = product_name.replace("|", pipe_esc)
    module_name_escaped = module_name.replace("|", pipe_esc)
    interface_name_escaped = interface_name.replace("|", pipe_esc)
    type_escaped = map_value(str(bug.get("type", "")), TYPE_LABELS).replace("|", pipe_esc)
    severity_escaped = map_value(str(bug.get("severity", "")), SEVERITY_LABELS).replace("|", pipe_esc)
    pri_escaped = normalize_text(str(bug.get("pri", ""))).replace("|", pipe_esc)
    status_escaped = map_value(str(bug.get("status", "")), STATUS_LABELS).replace("|", pipe_esc)
    assigned_to_escaped = account_name(str(bug.get("assignedTo", "")), users).replace("|", pipe_esc)
    opened_by_escaped = account_name(str(bug.get("openedBy", "")), users).replace("|", pipe_esc)
    opened_date_escaped = normalize_date(str(bug.get("openedDate", ""))).replace("|", pipe_esc)
    last_edited_by_escaped = account_name(str(bug.get("lastEditedBy", "")), users).replace("|", pipe_esc)
    last_edited_date_escaped = normalize_date(str(bug.get("lastEditedDate", ""))).replace("|", pipe_esc)

    return f"""---
bug_id: {json.dumps(bug_id, ensure_ascii=False)}
sprint_id: {json.dumps(sprint_id, ensure_ascii=False)}
sprint_name: {json.dumps(sprint_name, ensure_ascii=False)}
title: {json.dumps(title, ensure_ascii=False)}
interface_name: {json.dumps(interface_name, ensure_ascii=False)}
source_type: "zentao-api"
source_project_id: {json.dumps(str(bug.get("project", "")), ensure_ascii=False)}
source_assigned_to: {json.dumps(clean_scalar(str(bug.get("assignedTo", ""))), ensure_ascii=False)}
source_query: {json.dumps(source_query, ensure_ascii=False)}
zentao_bug_url: {json.dumps(zentao_bug_url, ensure_ascii=False)}
status: {json.dumps(map_value(str(bug.get("status", "")), STATUS_LABELS), ensure_ascii=False)}
severity: {json.dumps(map_value(str(bug.get("severity", "")), SEVERITY_LABELS), ensure_ascii=False)}
priority: {json.dumps(normalize_text(str(bug.get("pri", ""))), ensure_ascii=False)}
assignee: {json.dumps(account_name(str(bug.get("assignedTo", "")), users), ensure_ascii=False)}
opened_at: {json.dumps(normalize_date(str(bug.get("openedDate", ""))), ensure_ascii=False)}
last_synced_at: {json.dumps(sync_date, ensure_ascii=False)}
---

# BUG-{bug_id} {title}

## 基本信息

| 字段 | 值 |
| --- | --- |
| Bug编号 | {bug_id} |
| 标题 | {title_escaped} |
| 禅道链接 | {zentao_bug_url} |
| 所属迭代 | {sprint_name_escaped} |
| 所属产品 | {product_name_escaped} |
| 所属模块 | {module_name_escaped} |
| 接口/主题 | {interface_name_escaped} |
| Bug类型 | {type_escaped} |
| 严重程度 | {severity_escaped} |
| 优先级 | {pri_escaped} |
| Bug状态 | {status_escaped} |
| 指派给 | {assigned_to_escaped} |
| 创建人 | {opened_by_escaped} |
| 创建日期 | {opened_date_escaped} |
| 最后修改者 | {last_edited_by_escaped} |
| 修改日期 | {last_edited_date_escaped} |
| 来源 | `ZenTao API: {source_query}` |

## 问题描述

### 重现步骤

```text
{html_to_text(str(bug.get("steps", "")))}
```

## 初步分析

- 当前归类：{category}
- 需求核对：先对照相关需求、故事卡、原型或接口文档，不能直接相信 bug 单结论。
- 初步判断：{judgment}
- 建议排查入口：{entry}
- 风险提醒：{risk}

## 跟踪清单

- [ ] 已完成需求文档/原型/故事卡对照
- [ ] 已确认问题存在，或已判定为无法重现
- [ ] 已在本地或测试环境复现
- [ ] 已定位根因
- [ ] 已确定修复方案
- [ ] 已完成数据修复影响评估
- [ ] 已完成代码修复
- [ ] 已记录本地验证执行情况或跳过原因
- [ ] 已创建 MR
- [ ] MR 已完成 review
- [ ] MR 已合并
- [ ] 已回写禅道为已解决
- [ ] 已同步测试回归
- [ ] 已由测试角色关闭 bug（研发/执行代理不可直接关闭）

## 处理记录

| 日期 | 处理人 | 动作 | 说明 |
| --- | --- | --- | --- |
| {sync_date} | Codex | 文件初始化 | 根据禅道 API 同步基础信息并生成初步分析。 |

## 根因分析

- 待补充

## 修复方案

- 待补充

## 数据修复评估

- 待补充：评估此问题影响的相关数据，是否需要执行修复；如需架构评估，在此记录结论、责任人和跟进动作。

## 需求对照

- 待补充：记录对应需求、原型、故事卡或接口文档，以及当前代码行为为何与需求一致或不一致。

## 验证记录

- 待补充：默认不执行本地编译/测试，按团队规则直接提 MR，交由 MR 流水线继续验证；如果用户明确要求本地验证，在此记录执行命令和结果。

## 关联信息

- 相关需求：{story_label(bug)}
- 相关任务：{task_label(bug)}
- 反馈客户：{normalize_text(str(bug.get("found", "")))}
- 系统环境：{normalize_text(str(bug.get("os", "")))}
- 浏览器：{normalize_text(str(bug.get("browser", ""))).replace("chrome", "Chrome")}
- 影响版本：{build_name(str(bug.get("openedBuild", "")), build_pairs)}
- 解决者：{account_name(str(bug.get("resolvedBy", "")), users)}
- 解决方案：{map_value(str(bug.get("resolution", "")), RESOLUTION_LABELS)}
- 解决版本：{build_name(str(bug.get("resolvedBuild", "")), build_pairs)}
- 解决日期：{normalize_date(str(bug.get("resolvedDate", "")))}
- 关闭人：{account_name(str(bug.get("closedBy", "")), users)}
- 关闭日期：{normalize_date(str(bug.get("closedDate", "")))}
- 是否确认：{map_value(str(bug.get("confirmed", "")), CONFIRMED_LABELS)}
- 重复 ID：{duplicate_bug_label(str(bug.get("duplicateBug", "")))}
- 相关 Bug：{normalize_text(str(bug.get("linkBug", "")))}
- 相关用例：{normalize_text(str(bug.get("case", ""))) if clean_scalar(str(bug.get("case", ""))) not in {"", "0"} else BLANK_VALUE}
- 附件：{attachment_label(bug.get("files"))}
"""


def render_sprint_readme(
    *,
    sprint_id: str,
    sprint_name: str,
    project: dict[str, Any],
    assigned_to: str,
    assigned_to_name: str,
    sync_date: str,
    bugs: list[dict[str, Any]],
    users: dict[str, str],
    created_count: int,
    skipped_count: int,
) -> str:
    by_status = Counter(map_value(str(bug.get("status", "")), STATUS_LABELS) for bug in bugs)
    by_severity = Counter(map_value(str(bug.get("severity", "")), SEVERITY_LABELS) for bug in bugs)
    by_priority = Counter(normalize_text(str(bug.get("pri", ""))) for bug in bugs)

    status_summary = " / ".join(f"{name}:{count}" for name, count in sorted(by_status.items()))
    severity_summary = " / ".join(f"{name}:{count}" for name, count in sorted(by_severity.items()))
    priority_summary = " / ".join(f"P{name}:{count}" for name, count in sorted(by_priority.items()))

    table_lines = [
        "| Bug编号 | 标题 | 状态 | 严重程度 | 优先级 | 指派给 | 文件 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for bug in sorted(bugs, key=lambda item: int(clean_scalar(str(item.get("id", "0"))) or "0")):
        bug_id = clean_scalar(str(bug.get("id", "")))
        title = strip_bug_prefix(str(bug.get("title", ""))).replace("|", "\\|")
        link = f"[BUG-{bug_id}](./BUG-{bug_id}.md)"
        table_lines.append(
            f"| {bug_id} | {title} | {map_value(str(bug.get('status', '')), STATUS_LABELS)} | "
            f"{map_value(str(bug.get('severity', '')), SEVERITY_LABELS)} | {normalize_text(str(bug.get('pri', '')))} | "
            f"{account_name(str(bug.get('assignedTo', '')), users)} | {link} |"
        )

    table = "\n".join(table_lines)

    return f"""# {sprint_id}

## 迭代信息

- 迭代名称：{sprint_name}
- 禅道项目ID：{clean_scalar(str(project.get("id", "")))}
- 禅道项目类型：{normalize_text(project.get("type"))}
- 迭代状态：{normalize_text(project.get("status"))}
- 开始日期：{normalize_date(project.get("begin"))}
- 结束日期：{normalize_date(project.get("end"))}
- 同步来源：`ZenTao API`
- 同步范围：`project={clean_scalar(str(project.get("id", "")))}, assignedTo={assigned_to}`
- 负责人：{assigned_to_name}
- 同步日期：{sync_date}
- Bug 总数：{len(bugs)}
- 新建文件：{created_count}
- 保留已有文件：{skipped_count}

## 统计概览

- 状态分布：{status_summary}
- 严重程度分布：{severity_summary}
- 优先级分布：{priority_summary}

## 使用说明

- 单 bug 文件位于当前目录下的 `BUG-<bugId>.md`。
- 默认只补新增 bug，不覆盖已有跟踪记录。
- 如需强制刷新当前迭代文件，可重新执行同步脚本并加上 `--overwrite`。

## Bug 列表

{table}
"""


def main() -> None:
    args = parse_args()
    if not args.account or not args.password:
        raise ValueError("missing credentials, please pass --account/--password or set ZENTAO_ACCOUNT/ZENTAO_PASSWORD")

    repo_root = find_repo_root(args.repo_root)
    output_root = (
        Path(args.output_root).expanduser().resolve()
        if args.output_root
        else repo_root / "sprint_bug"
    )

    client = ZenTaoBugApiClient(args.base_url, args.account, args.password, args.timeout)
    client.login()

    project_page = fetch_project_bug_page(client, args.project_id)
    project = project_page.get("project", {})
    users = project_page.get("users", {})
    build_pairs: dict[str, str] = {}

    sprint_id = args.sprint_id or f"sprint-{args.project_id}"
    sprint_name = args.sprint_name or f"{normalize_text(project.get('name'))}(#{args.project_id})"
    sync_date = date.today().isoformat()
    source_query = f"project={args.project_id}; assignedTo={args.assigned_to}"

    entries: list[dict[str, Any]] = []
    for bug_id in fetch_user_bug_ids(client, args.assigned_to):
        bug_view = fetch_bug_view(client, bug_id)
        bug = bug_view["bug"]
        if bug.get("project") != args.project_id:
            continue
        build_pairs.update({str(key): str(value) for key, value in bug_view.get("builds", {}).items()})
        entries.append({"bug": bug, "bug_view": bug_view})

    bugs = [entry["bug"] for entry in entries]
    sprint_dir = output_root / sprint_id
    sprint_dir.mkdir(parents=True, exist_ok=True)

    created_count = 0
    skipped_count = 0

    for entry in sorted(entries, key=lambda item: int(clean_scalar(str(item["bug"].get("id", "0"))) or "0")):
        bug = entry["bug"]
        bug_id = clean_scalar(str(bug.get("id", "")))
        bug_path = sprint_dir / f"BUG-{bug_id}.md"
        if bug_path.exists() and not args.overwrite:
            skipped_count += 1
            continue

        bug_content = render_bug_markdown(
            bug=bug,
            bug_view=entry["bug_view"],
            sprint_id=sprint_id,
            sprint_name=sprint_name,
            sync_date=sync_date,
            source_query=source_query,
            users=users,
            build_pairs=build_pairs,
            base_url=args.base_url,
        )
        bug_path.write_text(bug_content, encoding="utf-8")
        created_count += 1

    sprint_readme = render_sprint_readme(
        sprint_id=sprint_id,
        sprint_name=sprint_name,
        project=project,
        assigned_to=args.assigned_to,
        assigned_to_name=account_name(args.assigned_to, users),
        sync_date=sync_date,
        bugs=bugs,
        users=users,
        created_count=created_count,
        skipped_count=skipped_count,
    )
    (sprint_dir / "README.md").write_text(sprint_readme, encoding="utf-8")

    print(f"sprint_dir={sprint_dir}")
    print(f"bugs_total={len(bugs)} created={created_count} skipped={skipped_count}")


if __name__ == "__main__":
    main()
