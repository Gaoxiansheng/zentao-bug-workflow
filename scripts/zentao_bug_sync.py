#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
from urllib.parse import urljoin


DEFAULT_BASE_URL = "https://your-zentao.example.com/zentao/"
DEFAULT_PROJECT_DEFAULTS = "references/project_defaults.json"
SCRIPT_DIR = Path(__file__).resolve().parent

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import sync_sprint_bugs
import zentao_bug_api


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Unified ZenTao bug sync entry for single bug and sprint sync."
    )
    parser.add_argument(
        "--repo-root",
        help="Repository root. Defaults to the nearest parent containing sprint_bug.",
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("ZENTAO_BASE_URL", DEFAULT_BASE_URL),
        help="ZenTao base URL. Defaults to $ZENTAO_BASE_URL or the company instance.",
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

    subparsers = parser.add_subparsers(dest="command", required=True)

    sync_bug = subparsers.add_parser(
        "sync-bug",
        help="Fetch one bug by bugId and write sprint_bug/sprint-<id>/BUG-<bugId>.md",
    )
    sync_bug.add_argument("bug_id", help="Bug ID, for example: 123456")
    sync_bug.add_argument(
        "--project-id",
        help="Override the project/sprint ID. Defaults to bug.project from ZenTao.",
    )
    sync_bug.add_argument(
        "--sprint-id",
        help="Override the local sprint folder name. Defaults to sprint-<project-id>.",
    )
    sync_bug.add_argument(
        "--sprint-name",
        help="Override the sprint display name. Defaults to the project name from ZenTao.",
    )
    sync_bug.add_argument(
        "--output-root",
        help="Optional output root. Defaults to <repo-root>/sprint_bug.",
    )
    sync_bug.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite an existing BUG-<bugId>.md file.",
    )

    sync_sprint = subparsers.add_parser(
        "sync-sprint",
        help="Use the skill-local sprint sync script for sprintId + assignee sync.",
    )
    sync_sprint.add_argument("--project-id", required=True, help="ZenTao project or sprint ID.")
    sync_sprint.add_argument(
        "--assigned-to",
        help="ZenTao assignee account. Defaults to $ZENTAO_ASSIGNED_TO, then $ZENTAO_ACCOUNT, then zentao.default_assigned_to.",
    )
    sync_sprint.add_argument("--sprint-id", help="Override the local sprint folder name.")
    sync_sprint.add_argument("--sprint-name", help="Override the sprint display name.")
    sync_sprint.add_argument(
        "--output-root",
        help="Optional output root. Defaults to <repo-root>/sprint_bug.",
    )
    sync_sprint.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing bug files.",
    )

    return parser


def require_credentials(args: argparse.Namespace) -> tuple[str, str]:
    if not args.account or not args.password:
        raise ValueError(
            "missing credentials, please pass --account/--password or set ZENTAO_ACCOUNT/ZENTAO_PASSWORD"
        )
    return args.account, args.password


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


def resolve_output_root(repo_root: Path, output_root: str | None) -> Path:
    if output_root:
        return Path(output_root).expanduser().resolve()
    return repo_root / "sprint_bug"


def load_project_defaults(skill_root: Path) -> dict[str, Any]:
    defaults_path = skill_root / DEFAULT_PROJECT_DEFAULTS
    with defaults_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def extract_system_environment(markdown: str) -> str:
    match = re.search(r"^- 系统环境：(.+)$", markdown, flags=re.MULTILINE)
    if not match:
        return ""
    return match.group(1).strip()


def recommended_base_branch(system_environment: str, defaults: dict[str, Any]) -> str:
    branch_mapping = defaults.get("branch", {}).get("by_system_environment", {})
    if not isinstance(branch_mapping, dict):
        return ""
    return str(branch_mapping.get(system_environment, "")).strip()


def recommended_mr_target_branches(system_environment: str, defaults: dict[str, Any]) -> list[str]:
    branch_mapping = defaults.get("branch", {}).get("mr_targets_by_system_environment", {})
    if not isinstance(branch_mapping, dict):
        return []
    targets = branch_mapping.get(system_environment, [])
    if not isinstance(targets, list):
        return []
    return [str(target).strip() for target in targets if str(target).strip()]


def default_assigned_to(defaults: dict[str, Any]) -> str:
    for env_name in ("ZENTAO_ASSIGNED_TO", "ZENTAO_ACCOUNT"):
        env_value = os.getenv(env_name, "").strip()
        if env_value:
            return env_value

    zentao_defaults = defaults.get("zentao", {})
    if not isinstance(zentao_defaults, dict):
        return ""
    return str(zentao_defaults.get("default_assigned_to", "")).strip()


def default_mr_assignee(defaults: dict[str, Any]) -> str:
    # MR 指派顺序调整为：用户显式指定 > 当前执行者自己。
    # 不再支持从 project_defaults.json 读取默认 MR 指派人。
    return ""


def expand_relative_image_urls(markdown: str, defaults: dict[str, Any]) -> str:
    zentao_defaults = defaults.get("zentao", {})
    if isinstance(zentao_defaults, dict) and not zentao_defaults.get(
        "expand_relative_image_urls", True
    ):
        return markdown

    # 优先使用环境变量 ZENTAO_BASE_URL，未设置时再回退到项目配置
    base_url = os.getenv("ZENTAO_BASE_URL", "").strip()
    if not base_url:
        base_url = str(
            (zentao_defaults or {}).get("base_url") if isinstance(zentao_defaults, dict) else ""
        ).strip()
    base_url = (base_url or DEFAULT_BASE_URL).rstrip("/") + "/"

    def replace(match: re.Match[str]) -> str:
        relative_path = match.group(1)
        return f"[图片] {urljoin(base_url, relative_path)}"

    return re.sub(r"\[图片\]\s+(/zentao/\S+)", replace, markdown)


def insert_section_before(markdown: str, section_title: str, anchor_title: str, body: str) -> str:
    if f"\n## {section_title}\n" in markdown:
        return markdown
    anchor = f"\n## {anchor_title}\n"
    section = f"\n## {section_title}\n\n{body.rstrip()}\n"
    if anchor in markdown:
        return markdown.replace(anchor, section + anchor, 1)
    return markdown.rstrip() + section + "\n"


def ensure_branch_suggestion(markdown: str, bug_id: str, defaults: dict[str, Any]) -> str:
    system_environment = extract_system_environment(markdown)
    base_branch = recommended_base_branch(system_environment, defaults) or "待人工确认"
    mr_targets = recommended_mr_target_branches(system_environment, defaults)
    body = (
        f"- 系统环境：{system_environment or '未填写'}\n"
        f"- 推荐基线分支：{base_branch}\n"
        f"- 推荐修复分支：fix-{bug_id}-dev\n"
        f"- 推荐 MR 目标分支：{', '.join(mr_targets) if mr_targets else '待人工确认'}\n"
    )
    return insert_section_before(markdown, "分支建议", "跟踪清单", body)


def ensure_uncertainty_section(markdown: str, defaults: dict[str, Any]) -> str:
    uncertainty = defaults.get("uncertainty", {})
    if not isinstance(uncertainty, dict):
        uncertainty = {}

    section_title = str(uncertainty.get("section_title") or "待确认与人工介入").strip()
    default_status = str(uncertainty.get("default_status") or "无阻塞").strip()
    default_items = uncertainty.get("default_items", [])

    lines = [f"- 当前状态：{default_status}"]
    if isinstance(default_items, list):
        lines.extend(f"- {str(item).strip()}" for item in default_items if str(item).strip())
    body = "\n".join(lines)
    return insert_section_before(markdown, section_title, "验证记录", body)


def post_process_bug_markdown(markdown: str, bug_id: str, defaults: dict[str, Any]) -> str:
    result = expand_relative_image_urls(markdown, defaults)
    result = ensure_branch_suggestion(result, bug_id, defaults)
    result = ensure_uncertainty_section(result, defaults)
    return result


def post_process_bug_file(path: Path, defaults: dict[str, Any]) -> None:
    content = path.read_text(encoding="utf-8")
    bug_id = path.stem.replace("BUG-", "", 1)
    updated = post_process_bug_markdown(content, bug_id, defaults)
    if updated != content:
        path.write_text(updated, encoding="utf-8")


def run_sync_sprint(args: argparse.Namespace, repo_root: Path) -> int:
    account, password = require_credentials(args)
    skill_root = Path(__file__).resolve().parent.parent
    defaults = load_project_defaults(skill_root)
    assigned_to = args.assigned_to or default_assigned_to(defaults)
    if not assigned_to:
        raise ValueError("missing --assigned-to, ZENTAO_ASSIGNED_TO, ZENTAO_ACCOUNT, and zentao.default_assigned_to")
    output_root = resolve_output_root(repo_root, args.output_root)
    command = [
        sys.executable,
        str(SCRIPT_DIR / "sync_sprint_bugs.py"),
        "--base-url",
        args.base_url,
        "--account",
        account,
        "--password",
        password,
        "--timeout",
        str(args.timeout),
        "--project-id",
        args.project_id,
        "--assigned-to",
        assigned_to,
    ]
    if args.sprint_id:
        command.extend(["--sprint-id", args.sprint_id])
    if args.sprint_name:
        command.extend(["--sprint-name", args.sprint_name])
    command.extend(["--output-root", str(output_root)])
    if args.overwrite:
        command.append("--overwrite")

    completed = subprocess.run(command, check=False)
    if completed.returncode != 0:
        return completed.returncode

    sprint_id = args.sprint_id or f"sprint-{args.project_id}"
    sprint_dir = output_root / sprint_id
    for bug_path in sorted(sprint_dir.glob("BUG-*.md")):
        post_process_bug_file(bug_path, defaults)

    print(f"post_processed_sprint_dir={sprint_dir}")
    print(f"default_assigned_to={assigned_to}")
    print(f"default_mr_assignee={default_mr_assignee(defaults) or '未配置'}")
    return 0


def run_sync_bug(args: argparse.Namespace, repo_root: Path) -> int:
    account, password = require_credentials(args)
    skill_root = Path(__file__).resolve().parent.parent
    defaults = load_project_defaults(skill_root)

    client = zentao_bug_api.ZenTaoBugApiClient(args.base_url, account, password, args.timeout)
    client.login()

    bug_view = zentao_bug_api.fetch_bug_view(client, args.bug_id)
    bug = bug_view["bug"]

    project_id = str(args.project_id or bug.get("project") or "").strip()
    if not project_id:
        raise ValueError(f"bug {args.bug_id} does not contain a usable project id")

    project_page = zentao_bug_api.fetch_project_bug_page(client, project_id)
    project = project_page.get("project", {})
    users = project_page.get("users", {})
    build_pairs = {str(key): str(value) for key, value in bug_view.get("builds", {}).items()}

    sprint_id = args.sprint_id or f"sprint-{project_id}"
    sprint_name = args.sprint_name or f"{sync_sprint_bugs.normalize_text(project.get('name'))}(#{project_id})"
    sync_date = sync_sprint_bugs.date.today().isoformat()
    source_query = f"bugId={args.bug_id}"

    output_root = resolve_output_root(repo_root, args.output_root)
    sprint_dir = output_root / sprint_id
    sprint_dir.mkdir(parents=True, exist_ok=True)

    bug_id = sync_sprint_bugs.clean_scalar(str(bug.get("id", "")))
    bug_path = sprint_dir / f"BUG-{bug_id}.md"
    existed = bug_path.exists()

    if existed and not args.overwrite:
        post_process_bug_file(bug_path, defaults)
        current_content = bug_path.read_text(encoding="utf-8")
        system_environment = extract_system_environment(current_content)
        base_branch = recommended_base_branch(system_environment, defaults) or "待人工确认"
        mr_targets = recommended_mr_target_branches(system_environment, defaults)
        print(f"repo_root={repo_root}")
        print(f"sprint_dir={sprint_dir}")
        print(f"bug_path={bug_path}")
        print("status=skipped")
        print("reason=existing file preserved; pass --overwrite to refresh")
        print(f"system_environment={system_environment or '未填写'}")
        print(f"recommended_base_branch={base_branch}")
        print(f"recommended_mr_targets={','.join(mr_targets) if mr_targets else '待人工确认'}")
        print(f"default_mr_assignee={default_mr_assignee(defaults) or '未配置'}")
        print("readme_updated=no")
        return 0

    bug_content = sync_sprint_bugs.render_bug_markdown(
        bug=bug,
        bug_view=bug_view,
        sprint_id=sprint_id,
        sprint_name=sprint_name,
        sync_date=sync_date,
        source_query=source_query,
        users=users,
        build_pairs=build_pairs,
        base_url=args.base_url,
    )
    bug_content = post_process_bug_markdown(bug_content, bug_id, defaults)
    bug_path.write_text(bug_content, encoding="utf-8")

    system_environment = extract_system_environment(bug_content)
    base_branch = recommended_base_branch(system_environment, defaults) or "待人工确认"
    mr_targets = recommended_mr_target_branches(system_environment, defaults)

    print(f"repo_root={repo_root}")
    print(f"sprint_dir={sprint_dir}")
    print(f"bug_path={bug_path}")
    print(f"status={'updated' if existed else 'created'}")
    print(f"project_id={project_id}")
    print(f"system_environment={system_environment or '未填写'}")
    print(f"recommended_base_branch={base_branch}")
    print(f"recommended_mr_targets={','.join(mr_targets) if mr_targets else '待人工确认'}")
    print(f"default_mr_assignee={default_mr_assignee(defaults) or '未配置'}")
    print("readme_updated=no")
    return 0


def main() -> int:
    args = build_parser().parse_args()

    try:
        repo_root = find_repo_root(args.repo_root)
        if args.command == "sync-sprint":
            return run_sync_sprint(args, repo_root)
        if args.command == "sync-bug":
            return run_sync_bug(args, repo_root)
        raise ValueError(f"unsupported command: {args.command}")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
