#!/usr/bin/env python3
"""
GitLab Merge Request 创建工具
兼容 Linux / macOS / Windows (Python 3.6+)

依赖：仅使用 Python 标准库，无需额外安装

环境变量（必须提前设置）：
  GITLAB_TOKEN   GitLab Personal Access Token
  GITLAB_URL            GitLab 实例地址，例如 https://gitlab.example.com
                        （可选，未设置时从 git remote 自动推断）

用法示例：
  python scripts/create_mr.py \
      --title "fix: 修复某个问题"

  python scripts/create_mr.py \
      --source fix-my-branch \
      --target develop \
      --title "fix: 修复某个问题" \
      --assignee zhangsan \
      --draft \
      --remove-source

Windows PowerShell 设置环境变量：
  $env:GITLAB_TOKEN = "your_token_here"

Linux / macOS 设置环境变量：
  export GITLAB_TOKEN="your_token_here"
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request


def _request(method, url, token, payload=None):
    """发起 HTTP 请求，统一处理错误。"""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "PRIVATE-TOKEN": token,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        print("[ERROR] HTTP {}: {}".format(exc.code, body), file=sys.stderr)
        sys.exit(1)


def _run_git(args):
    try:
        return subprocess.check_output(args, stderr=subprocess.DEVNULL).decode().strip()
    except subprocess.CalledProcessError:
        return ""


def get_token():
    token = os.environ.get("GITLAB_TOKEN", "").strip()
    if not token:
        print(
            "[ERROR] 未找到 GITLAB_TOKEN 环境变量。\n"
            "  Linux/macOS: export GITLAB_TOKEN='your_token'\n"
            "  Windows:     $env:GITLAB_TOKEN = 'your_token'",
            file=sys.stderr,
        )
        sys.exit(1)
    return token


def detect_current_branch():
    branch = _run_git(["git", "branch", "--show-current"])
    if not branch:
        print("[ERROR] 无法自动识别当前分支，请通过 --source 显式传入。", file=sys.stderr)
        sys.exit(1)
    return branch


def detect_gitlab_info():
    """
    从 git remote origin 自动推断 GitLab 地址和项目路径。
    返回 (gitlab_base_url, project_path_encoded)
    """
    remote = _run_git(["git", "remote", "get-url", "origin"])
    if not remote:
        return None, None

    ssh_match = re.match(r"git@([^:]+):(.+?)(?:\.git)?$", remote)
    if ssh_match:
        host, path = ssh_match.groups()
        web_host = host.replace("git.", "gitlab.", 1) if host.startswith("git.") else host
        gitlab_url = "http://{}".format(web_host)
        return gitlab_url, urllib.parse.quote(path, safe="")

    http_match = re.match(r"(https?://[^/]+)/(.+?)(?:\.git)?$", remote)
    if http_match:
        base, path = http_match.groups()
        return base, urllib.parse.quote(path, safe="")

    return None, None


def resolve_assignee_id(gitlab_url, token, username):
    """通过用户名查找 GitLab user ID。"""
    url = "{}/api/v4/users?username={}".format(
        gitlab_url,
        urllib.parse.quote(username),
    )
    users = _request("GET", url, token)
    if not users:
        print("[ERROR] 找不到用户: {}".format(username), file=sys.stderr)
        sys.exit(1)
    return users[0]["id"]


def normalize_title(title, draft):
    if not draft:
        return title
    if re.match(r"^(Draft:|WIP:)", title, re.IGNORECASE):
        return title
    return "Draft: {}".format(title)


def find_existing_open_mr(gitlab_url, project_encoded, token, source_branch, target_branch):
    """避免重复创建相同 source/target 的打开中 MR。"""
    params = urllib.parse.urlencode(
        {
            "state": "opened",
            "source_branch": source_branch,
            "target_branch": target_branch,
        }
    )
    url = "{}/api/v4/projects/{}/merge_requests?{}".format(
        gitlab_url,
        project_encoded,
        params,
    )
    merge_requests = _request("GET", url, token)
    if merge_requests:
        return merge_requests[0]
    return None


def parse_args():
    parser = argparse.ArgumentParser(
        description="通过 GitLab API 创建 Merge Request",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--url", help="GitLab 实例地址（优先级高于 GITLAB_URL 环境变量）")
    parser.add_argument("--project", help="项目路径，例如 group/project（可自动推断）")
    parser.add_argument("--source", help="源分支名，默认自动识别当前分支")
    parser.add_argument("--target", default="develop", help="目标分支名，默认 develop")
    parser.add_argument("--title", required=True, help="MR 标题")
    parser.add_argument("--description", default="", help="MR 描述")
    parser.add_argument("--assignee", help="指派人 GitLab 用户名")
    parser.add_argument(
        "--draft",
        action="store_true",
        help="创建 Draft MR，会自动在标题前加 Draft: ",
    )
    parser.add_argument(
        "--remove-source",
        action="store_true",
        help="MR 合并后自动删除源分支",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    token = get_token()
    source_branch = args.source or detect_current_branch()

    gitlab_url = args.url or os.environ.get("GITLAB_URL", "").strip()
    project_encoded = None

    if not gitlab_url or not args.project:
        auto_url, auto_project = detect_gitlab_info()
        gitlab_url = gitlab_url or auto_url
        if args.project:
            project_encoded = urllib.parse.quote(args.project, safe="")
        else:
            project_encoded = auto_project
    else:
        project_encoded = urllib.parse.quote(args.project, safe="")

    if not gitlab_url or not project_encoded:
        print(
            "[ERROR] 无法确定 GitLab 地址或项目路径。\n"
            "  请通过 --url 和 --project 参数手动指定，\n"
            "  或设置 GITLAB_URL 环境变量。",
            file=sys.stderr,
        )
        sys.exit(1)

    gitlab_url = gitlab_url.rstrip("/")
    api_base = "{}/api/v4/projects/{}".format(gitlab_url, project_encoded)
    title = normalize_title(args.title, args.draft)

    existing_mr = find_existing_open_mr(
        gitlab_url,
        project_encoded,
        token,
        source_branch,
        args.target,
    )
    if existing_mr:
        print("ℹ️ 已存在打开中的 MR，跳过重复创建。")
        print("   标题 : {}".format(existing_mr.get("title", "")))
        print("   状态 : {}".format(existing_mr.get("state", "")))
        print("   链接 : {}".format(existing_mr.get("web_url", "")))
        return

    payload = {
        "source_branch": source_branch,
        "target_branch": args.target,
        "title": title,
        "description": args.description,
        "remove_source_branch": args.remove_source,
    }

    if args.assignee:
        assignee_id = resolve_assignee_id(gitlab_url, token, args.assignee)
        payload["assignee_id"] = assignee_id
        print("[INFO] 指派给: {} (id={})".format(args.assignee, assignee_id))

    print("[INFO] 正在创建 MR: {}".format(title))
    print("[INFO] {} → {} | 项目: {}".format(source_branch, args.target, project_encoded))

    result = _request("POST", "{}/merge_requests".format(api_base), token, payload)

    if "web_url" in result:
        print("\n✅ MR 创建成功！")
        print("   标题 : {}".format(result.get("title", "")))
        print("   状态 : {}".format(result.get("state", "")))
        print("   链接 : {}".format(result.get("web_url", "")))
    else:
        print("[WARN] 响应内容: {}".format(result))


if __name__ == "__main__":
    main()
