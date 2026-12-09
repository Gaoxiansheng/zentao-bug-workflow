#!/usr/bin/env python3

from __future__ import annotations

import argparse
from datetime import date
import json
import os
from pathlib import Path
import re
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


DEFAULT_BASE_URL = "https://your-zentao.example.com/zentao/"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_PROJECT_DEFAULTS = SCRIPT_DIR.parent / "references" / "project_defaults.json"


@dataclass
class SessionInfo:
    name: str
    value: str
    rand: int | None = None


class ZenTaoBugApiClient:
    def __init__(self, base_url: str, account: str, password: str, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.account = account
        self.password = password
        self.timeout = timeout
        self.session: SessionInfo | None = None

    def get_session(self) -> SessionInfo:
        response = self._request("GET", "api-getsessionid.json")
        payload = self._normalize_response(response)
        data = payload.get("data")
        if not isinstance(data, dict):
            raise RuntimeError(f"unexpected session payload: {payload}")

        self.session = SessionInfo(
            name=str(data["sessionName"]),
            value=str(data["sessionID"]),
            rand=data.get("rand"),
        )
        return self.session

    def login(self) -> dict[str, Any]:
        if self.session is None:
            self.get_session()

        response = self._request(
            "POST",
            self._append_session("user-login.json"),
            {"account": self.account, "password": self.password},
        )
        payload = self._normalize_response(response)
        self._ensure_success(payload, "login")
        return payload

    def call_path(self, path: str) -> dict[str, Any]:
        if self.session is None:
            self.get_session()

        response = self._request("GET", self._append_session(path))
        payload = self._normalize_response(response)
        self._ensure_success(payload, path)
        return payload

    def post_path(self, path: str, form_data: dict[str, str]) -> dict[str, Any]:
        if self.session is None:
            self.get_session()

        response = self._request("POST", self._append_session(path), form_data)
        payload = self._normalize_response(response)
        self._ensure_success(payload, path)
        return payload

    def call_model(self, model: str, method: str, params: dict[str, str]) -> dict[str, Any]:
        segments = ["api-getmodel", model, method]
        for key, value in params.items():
            segments.append(f"{key}={value}")

        encoded = [urllib.parse.quote(segment, safe="=,._-") for segment in segments]
        path = f"{'-'.join(encoded)}.json"
        return self.call_path(path)

    def _append_session(self, path: str) -> str:
        assert self.session is not None
        separator = "&" if "?" in path else "?"
        name = urllib.parse.quote(self.session.name, safe="")
        value = urllib.parse.quote(self.session.value, safe="")
        return f"{path}{separator}{name}={value}"

    def _request(
        self, method: str, path: str, form_data: dict[str, str] | None = None
    ) -> dict[str, Any]:
        url = urllib.parse.urljoin(self.base_url, path.lstrip("/"))
        headers = {"Accept": "application/json"}
        data: bytes | None = None

        if form_data is not None:
            data = urllib.parse.urlencode(form_data).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"

        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            body_bytes = response.read()
        try:
            body = body_bytes.decode("utf-8")
        except UnicodeDecodeError:
            body = body_bytes.decode("utf-8", errors="ignore")
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            if "ERROR:" in body:
                return {"status": "failed", "raw": body}
            return {"status": "success", "raw": body}

    def _ensure_success(self, payload: dict[str, Any], action: str) -> None:
        if payload.get("status") == "success":
            return
        raise RuntimeError(f"{action} failed: {json.dumps(payload, ensure_ascii=False)}")

    def _normalize_response(self, payload: Any) -> Any:
        if isinstance(payload, dict):
            return {key: self._normalize_response(value) for key, value in payload.items()}
        if isinstance(payload, list):
            return [self._normalize_response(item) for item in payload]
        if isinstance(payload, str):
            text = payload.strip()
            if text.startswith("{") or text.startswith("["):
                try:
                    return self._normalize_response(json.loads(text))
                except json.JSONDecodeError:
                    return payload
        return payload


def parse_params(items: list[str]) -> dict[str, str]:
    params: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"invalid --param {item!r}, expected KEY=VALUE")
        key, value = item.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"invalid --param {item!r}, key cannot be empty")
        params[key] = value
    return params


def require_credentials(args: argparse.Namespace) -> tuple[str, str]:
    if not args.account or not args.password:
        raise ValueError(
            "missing credentials, please pass --account/--password or set ZENTAO_ACCOUNT/ZENTAO_PASSWORD"
        )
    return args.account, args.password


def load_project_defaults() -> dict[str, Any]:
    if not DEFAULT_PROJECT_DEFAULTS.is_file():
        return {}
    with DEFAULT_PROJECT_DEFAULTS.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def default_resolution_options() -> dict[str, str]:
    defaults = load_project_defaults()
    zentao = defaults.get("zentao", {})
    if not isinstance(zentao, dict):
        return {}
    resolve = zentao.get("resolve", {})
    if not isinstance(resolve, dict):
        return {}
    options = resolve.get("resolution_options", {})
    if not isinstance(options, dict):
        return {}
    return {str(key): str(value) for key, value in options.items() if str(key).strip()}


def forbidden_resolution_values() -> set[str]:
    defaults = load_project_defaults()
    zentao = defaults.get("zentao", {})
    if not isinstance(zentao, dict):
        return set()
    resolve = zentao.get("resolve", {})
    if not isinstance(resolve, dict):
        return set()
    values = resolve.get("forbidden_resolution_values", [])
    if not isinstance(values, list):
        return set()
    return {str(item).strip() for item in values if str(item).strip()}


def required_resolve_comment_sections() -> list[str]:
    defaults = load_project_defaults()
    zentao = defaults.get("zentao", {})
    if not isinstance(zentao, dict):
        return []
    resolve = zentao.get("resolve", {})
    if not isinstance(resolve, dict):
        return []
    sections = resolve.get("required_comment_sections", [])
    if not isinstance(sections, list):
        return []
    return [str(item).strip() for item in sections if str(item).strip()]


def resolve_comment_sections_inline_required() -> bool:
    defaults = load_project_defaults()
    zentao = defaults.get("zentao", {})
    if not isinstance(zentao, dict):
        return False
    resolve = zentao.get("resolve", {})
    if not isinstance(resolve, dict):
        return False
    return bool(resolve.get("required_comment_sections_inline"))


def resolve_comment_sections_non_empty_required() -> bool:
    defaults = load_project_defaults()
    zentao = defaults.get("zentao", {})
    if not isinstance(zentao, dict):
        return False
    resolve = zentao.get("resolve", {})
    if not isinstance(resolve, dict):
        return False
    return bool(resolve.get("required_comment_sections_non_empty"))


def resolve_comment_blank_line_before_sections_required() -> bool:
    defaults = load_project_defaults()
    zentao = defaults.get("zentao", {})
    if not isinstance(zentao, dict):
        return False
    resolve = zentao.get("resolve", {})
    if not isinstance(resolve, dict):
        return False
    return bool(resolve.get("required_blank_line_before_sections"))


def validate_resolve_comment(comment: str) -> None:
    sections = required_resolve_comment_sections()
    if not sections:
        return

    missing: list[str] = []
    invalid_inline: list[str] = []
    empty_content: list[str] = []
    missing_blank_line: list[str] = []
    inline_required = resolve_comment_sections_inline_required()
    non_empty_required = resolve_comment_sections_non_empty_required()
    blank_line_required = resolve_comment_blank_line_before_sections_required()

    for index, section in enumerate(sections):
        line_pattern = re.compile(
            rf"(^|\n)\s*{re.escape(section)}\s*[：:](?P<content>[^\n]*)",
            flags=re.MULTILINE,
        )
        line_match = line_pattern.search(comment)
        if not line_match:
            missing.append(section)
            continue

        line_content = line_match.group("content").strip()
        if inline_required and not line_content:
            invalid_inline.append(section)
        if non_empty_required and not line_content:
            empty_content.append(section)
        if blank_line_required and index > 0:
            title_start = line_match.start("content")
            line_prefix = comment[:title_start]
            colon_index = line_prefix.rfind(f"{section}：")
            if colon_index == -1:
                colon_index = line_prefix.rfind(f"{section}:")
            prefix = comment[:colon_index] if colon_index != -1 else comment[:line_match.start()]
            if not prefix.endswith("\n\n"):
                missing_blank_line.append(section)

    if missing:
        missing_text = "、".join(f"{section}：" for section in missing)
        required = "、".join(f"{section}：" for section in sections)
        raise ValueError(
            f"resolve comment is missing required sections: {missing_text}. "
            f"Required section titles: {required}"
        )

    if invalid_inline:
        invalid_text = "、".join(f"{section}：" for section in invalid_inline)
        raise ValueError(
            "resolve comment sections must keep content on the same line as the title: "
            f"{invalid_text}"
        )

    if empty_content:
        empty_text = "、".join(f"{section}：" for section in empty_content)
        raise ValueError(
            f"resolve comment sections cannot be empty: {empty_text}"
        )

    if missing_blank_line:
        blank_line_text = "、".join(f"{section}：" for section in missing_blank_line)
        raise ValueError(
            "resolve comment sections must be separated by a blank line before each new section: "
            f"{blank_line_text}"
        )


def fetch_resolve_options_html(client: "ZenTaoBugApiClient", bug_id: str) -> list[dict[str, str]]:
    if client.session is None:
        client.get_session()

    response = client._request("GET", client._append_session(f"bug-resolve-{bug_id}.html"))
    raw_html = response.get("raw", "")
    if not isinstance(raw_html, str) or not raw_html:
        return []

    marker = "name='resolution'"
    start = raw_html.find(marker)
    if start == -1:
        return []

    end = raw_html.find("</select>", start)
    if end == -1:
        return []

    block = raw_html[start:end]
    options: list[dict[str, str]] = []
    for value, title, label in re.findall(
        r"<option value='([^']*)'[^>]*title='([^']*)'[^>]*>(.*?)</option>",
        block,
        flags=re.S | re.I,
    ):
        clean_value = value.strip()
        clean_label = re.sub(r"<[^>]+>", "", label).strip()
        clean_title = title.strip() or clean_label
        if not clean_value:
            continue
        options.append({"value": clean_value, "label": clean_label or clean_title})

    return options


def normalize_resolution(
    client: "ZenTaoBugApiClient", bug_id: str, raw_resolution: str
) -> tuple[str, dict[str, str]]:
    resolution = raw_resolution.strip()
    live_options = fetch_resolve_options_html(client, bug_id)
    options = {item["value"]: item["label"] for item in live_options if item.get("value")}
    source = "live-form"

    if not options:
        options = default_resolution_options()
        source = "project-defaults"

    if options:
        label_to_value = {label: value for value, label in options.items()}
        if resolution in options:
            normalized = resolution
        elif resolution in label_to_value:
            normalized = label_to_value[resolution]
        else:
            allowed = ", ".join(f"{value} ({label})" for value, label in options.items())
            raise ValueError(
                f"unsupported --resolution {raw_resolution!r}; allowed from {source}: {allowed}"
            )
    else:
        normalized = resolution

    forbidden = forbidden_resolution_values()
    if normalized in forbidden:
        raise ValueError(
            f"--resolution {raw_resolution!r} is forbidden for this ZenTao instance; use resolve-options to inspect allowed values"
        )

    return normalized, options


def build_resolve_payload(args: argparse.Namespace) -> dict[str, str]:
    validate_resolve_comment(args.comment)

    payload = {
        "resolution": args.resolution,
        "resolvedBuild": args.resolved_build,
        "resolvedDate": args.resolved_date,
        "assignedTo": args.assigned_to,
        "comment": args.comment,
    }

    if args.build_project:
        payload["buildProject"] = args.build_project
    if args.build_name:
        payload["buildName"] = args.build_name
    if args.create_build:
        payload["createBuild"] = "1"
    if args.duplicate_bug:
        payload["duplicateBug"] = args.duplicate_bug

    if args.resolution == "duplicate" and not args.duplicate_bug:
        raise ValueError("--duplicate-bug is required when --resolution=duplicate")

    return payload


def build_project_bugs_path(project_id: str, order_by: str = "status,id_desc") -> str:
    if order_by and order_by != "status,id_desc":
        return f"project-bug-{project_id}-{order_by}.json"
    return f"project-bug-{project_id}.json"


def fetch_bug_view(client: ZenTaoBugApiClient, bug_id: str) -> dict[str, Any]:
    return client.call_path(f"bug-view-{bug_id}.json")["data"]


def fetch_user_bug_ids(client: ZenTaoBugApiClient, account: str) -> list[str]:
    payload = client.call_model("bug", "getUserBugPairs", {"account": account})
    return sorted((str(bug_id) for bug_id in payload["data"].keys()), key=int, reverse=True)


def fetch_project_bug_page(
    client: ZenTaoBugApiClient, project_id: str, order_by: str = "status,id_desc"
) -> dict[str, Any]:
    return client.call_path(build_project_bugs_path(project_id, order_by))["data"]


def fetch_project_bugs(
    client: ZenTaoBugApiClient,
    project_id: str,
    assigned_to: str | None = None,
    order_by: str = "status,id_desc",
) -> list[dict[str, Any]]:
    if assigned_to:
        bugs: list[dict[str, Any]] = []
        for bug_id in fetch_user_bug_ids(client, assigned_to):
            bug_view = fetch_bug_view(client, bug_id)
            bug = bug_view["bug"]
            if bug.get("project") == project_id:
                bugs.append(bug)
        return bugs

    return fetch_project_bug_page(client, project_id, order_by).get("bugs", [])


def build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ZenTao bug API client for the company instance."
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("ZENTAO_BASE_URL", DEFAULT_BASE_URL),
        help="ZenTao base URL, must include the deployment path, for example: https://host/zentao/",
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

    subparsers.add_parser("login", help="Only verify login.")
    subparsers.add_parser("my-bugs", help="Fetch the current user's assigned bug list.")

    bug_pairs = subparsers.add_parser("bug-pairs", help="Fetch bug id-title pairs for one account.")
    bug_pairs.add_argument(
        "--target-account",
        help="Account to query. Defaults to the login account.",
    )

    project_bugs = subparsers.add_parser(
        "project-bugs",
        help="Fetch bugs in one project/sprint, optionally filtered by assignee.",
    )
    project_bugs.add_argument("project_id", help="Project or sprint ID, for example: 12345")
    project_bugs.add_argument(
        "--assigned-to",
        help="Filter by assignee account, for example: <account>",
    )
    project_bugs.add_argument(
        "--order-by",
        default="status,id_desc",
        help="Order by expression used by ZenTao. Default: status,id_desc.",
    )
    project_bugs.add_argument(
        "--brief",
        action="store_true",
        help="Only print a compact summary instead of the full payload.",
    )

    resolve_form = subparsers.add_parser(
        "resolve-form",
        help="Fetch the bug resolve page payload for one bug.",
    )
    resolve_form.add_argument("bug_id", help="Bug ID, for example: 123456")

    resolve_options = subparsers.add_parser(
        "resolve-options",
        help="Fetch the current bug resolve solution options from the live ZenTao form.",
    )
    resolve_options.add_argument("bug_id", help="Bug ID, for example: 123456")

    resolve_bug = subparsers.add_parser(
        "resolve-bug",
        help="Prepare or execute a bug resolve request.",
    )
    resolve_bug.add_argument("bug_id", help="Bug ID, for example: 123456")
    resolve_bug.add_argument(
        "--resolution",
        required=True,
        help="ZenTao resolution code or label. Use `resolve-options <bugId>` to inspect allowed values for this instance.",
    )
    resolve_bug.add_argument("--resolved-build", default="", help="Resolved build ID.")
    resolve_bug.add_argument(
        "--resolved-date",
        default=date.today().isoformat(),
        help="Resolved date in YYYY-MM-DD format. Defaults to today.",
    )
    resolve_bug.add_argument("--assigned-to", default="", help="Assignee account after resolving.")
    resolve_bug.add_argument("--comment", default="", help="Resolve comment.")
    resolve_bug.add_argument("--build-project", default="", help="Project ID when creating a new build.")
    resolve_bug.add_argument("--build-name", default="", help="Build name when creating a new build.")
    resolve_bug.add_argument(
        "--create-build",
        action="store_true",
        help="Create a new build together with the resolve action.",
    )
    resolve_bug.add_argument("--duplicate-bug", default="", help="Required when resolution=duplicate.")
    resolve_bug.add_argument(
        "--execute",
        action="store_true",
        help="Actually send the resolve request. Without this flag, the command only prints a dry-run payload.",
    )

    raw = subparsers.add_parser("raw", help="Call any page API path directly.")
    raw.add_argument(
        "path",
        help="A PATH_INFO endpoint relative to the ZenTao base, for example: my-bug-assignedToMe.json",
    )

    model = subparsers.add_parser("model", help="Call a super model API.")
    model.add_argument("model", help="Model name, for example: bug")
    model.add_argument("method", help="Method name, for example: getUserBugPairs")
    model.add_argument(
        "--param",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Model parameter. Repeatable.",
    )

    return parser


def main() -> int:
    args = build_cli().parse_args()

    try:
        account, password = require_credentials(args)
        client = ZenTaoBugApiClient(args.base_url, account, password, args.timeout)
        client.login()

        if args.command == "login":
            result: Any = {"status": "success", "message": "login verified"}
        elif args.command == "my-bugs":
            result = client.call_path("my-bug-assignedToMe.json")
        elif args.command == "bug-pairs":
            target_account = args.target_account or account
            result = client.call_model("bug", "getUserBugPairs", {"account": target_account})
        elif args.command == "project-bugs":
            bugs = fetch_project_bugs(
                client,
                project_id=args.project_id,
                assigned_to=args.assigned_to,
                order_by=args.order_by,
            )
            if args.brief:
                result = {
                    "project_id": args.project_id,
                    "assigned_to": args.assigned_to or "",
                    "count": len(bugs),
                    "bugs": [
                        {
                            "id": bug.get("id"),
                            "title": bug.get("title"),
                            "assignedTo": bug.get("assignedTo"),
                            "status": bug.get("status"),
                            "pri": bug.get("pri"),
                            "severity": bug.get("severity"),
                            "openedDate": bug.get("openedDate"),
                            "lastEditedDate": bug.get("lastEditedDate"),
                        }
                        for bug in bugs
                    ],
                }
            else:
                result = {
                    "project_id": args.project_id,
                    "assigned_to": args.assigned_to or "",
                    "count": len(bugs),
                    "bugs": bugs,
                }
        elif args.command == "resolve-form":
            result = client.call_path(f"bug-resolve-{args.bug_id}.json")
        elif args.command == "resolve-options":
            options = fetch_resolve_options_html(client, args.bug_id)
            if not options:
                options = [
                    {"value": value, "label": label}
                    for value, label in default_resolution_options().items()
                ]
            result = {
                "bug_id": args.bug_id,
                "count": len(options),
                "options": options,
                "forbidden_values": sorted(forbidden_resolution_values()),
            }
        elif args.command == "resolve-bug":
            path = f"bug-resolve-{args.bug_id}.json"
            normalized_resolution, options = normalize_resolution(client, args.bug_id, args.resolution)
            args.resolution = normalized_resolution
            form_data = build_resolve_payload(args)
            if args.execute:
                result = client.post_path(path, form_data)
            else:
                result = {
                    "dry_run": True,
                    "path": path,
                    "form_data": form_data,
                    "resolution_label": options.get(normalized_resolution, normalized_resolution),
                    "message": "Add --execute to actually resolve the bug in ZenTao.",
                }
        elif args.command == "raw":
            result = client.call_path(args.path)
        elif args.command == "model":
            result = client.call_model(args.model, args.method, parse_params(args.param))
        else:
            raise ValueError(f"unsupported command: {args.command}")

        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
