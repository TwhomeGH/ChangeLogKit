"""GitHub Actions workflow scan and optional action-runtime enrichment.

Local refs are always available without network. Runtime metadata lives in
each action repository's ``action.yml``; it is fetched only when a GitHub
token or an authenticated ``gh`` CLI is available. Without either, runtime is
reported as ``unknown`` rather than guessed.
"""

import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

from . import i18n

API = "https://api.github.com"
EOL_NODES = {"node12", "node16", "node20"}
CACHE_TTL = 600
MAX_REMOTE_LOOKUPS = 100
MAX_LOCAL_DEPTH = 5
REPORT_CACHE_MAX = 32
_cache = {}
_report_cache = {}
_USES = re.compile(r"^\s*(?:-\s*)?uses:\s*[\"']?([^\"'\s#]+)")


def _esc(value):
    return html.escape(str(value or ""), quote=True)


def _auth_mode():
    """回傳 env／gh／none；不讀取或回傳 token 本身。"""
    if os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"):
        return "env"
    if shutil.which("gh"):
        return "gh"
    return "none"


def _http_json(endpoint, token):
    request = urllib.request.Request(
        API + endpoint,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "User-Agent": "changelogkit-workflows",
        },
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def _gh_json(endpoint):
    """用已登入的 gh CLI 查詢；不把 token 帶進 changelogkit process。"""
    try:
        result = subprocess.run(
            ["gh", "api", endpoint],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    if result.returncode:
        return None
    try:
        return json.loads(result.stdout or "")
    except (json.JSONDecodeError, TypeError):
        return None


def _fetch_action_yml(repo, action_path, ref):
    """取得 action.yml 內容；回傳 ``(text, reason)``。"""
    mode = _auth_mode()
    if mode == "none":
        return None, "no-auth"
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    names = []
    if action_path:
        names.append(action_path.rstrip("/") + "/action.yml")
        names.append(action_path.rstrip("/") + "/action.yaml")
    names += ["action.yml", "action.yaml"]
    for name in names:
        query = urllib.parse.urlencode({"ref": ref})
        endpoint = "/repos/%s/contents/%s?%s" % (repo, name, query)
        data = None
        if token:
            try:
                data = _http_json(endpoint, token)
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    continue
                return None, "http-%d" % error.code
            except (OSError, ValueError):
                return None, "network"
        else:
            data = _gh_json(endpoint)
            if data is None:
                return None, "gh-auth"
        if not isinstance(data, dict) or not data.get("content"):
            continue
        try:
            return base64.b64decode(data["content"]).decode("utf-8", errors="replace"), ""
        except (ValueError, TypeError):
            continue
    return None, "metadata-missing"


def _runtime(repo, action_path, ref):
    """查詢 action runtime，回傳 ``(runtime, reason)``。"""
    key = (repo, action_path, ref)
    now = time.monotonic()
    cached = _cache.get(key)
    if cached and now - cached[0] < CACHE_TTL:
        return cached[1], cached[2]
    text, reason = _fetch_action_yml(repo, action_path, ref)
    if text is None:
        result = ("", reason)
    else:
        match = re.search(r"^\s*using:\s*['\"]?([A-Za-z0-9_-]+)", text, re.MULTILINE)
        result = ((match.group(1).lower() if match else ""), "" if match else "using-missing")
    _cache[key] = (now, result[0], result[1])
    return result


def _ref_kind(ref, kind):
    """判斷 ref 是 major tag、精確版本、SHA 或一般 branch。"""
    if kind == "local":
        return "local"
    if kind == "docker":
        return "docker"
    if kind == "workflow":
        return "workflow"
    value = str(ref or "").strip()
    if not value:
        return "none"
    if re.fullmatch(r"[0-9a-fA-F]{7,64}", value):
        return "sha"
    if re.fullmatch(r"v?\d+", value):
        return "major"
    if re.fullmatch(r"v?\d+\.\d+(?:\.\d+)?", value):
        return "exact"
    return "branch"


def _parse_version(value):
    """解析 ``v1.2.3``／``1.2``；非數字版本回傳 None。"""
    match = re.fullmatch(r"v?(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(value or "").strip())
    if not match:
        return None
    parts = [int(part or 0) for part in match.groups()]
    return tuple(parts)


def _compare_release(ref, ref_kind, latest):
    """比較目前 ref 與最新 release；不確定時回傳 unknown。"""
    if ref_kind == "sha":
        return "pinned"
    if ref_kind not in ("major", "exact") or not latest:
        return "unknown"
    current = _parse_version(ref)
    newest = _parse_version(latest)
    if current is None or newest is None:
        return "unknown"
    if ref_kind == "major":
        if newest[0] == current[0]:
            return "current"
        return "major" if newest[0] > current[0] else "unknown"
    if newest <= current:
        return "current" if newest == current else "unknown"
    return "major" if newest[0] > current[0] else "patch"


def _latest_release(repo):
    """查詢最新 release tag；回傳 ``(tag, reason)``。"""
    key = ("release", repo)
    now = time.monotonic()
    cached = _cache.get(key)
    if cached and now - cached[0] < CACHE_TTL:
        return cached[1], cached[2]
    mode = _auth_mode()
    if mode == "none":
        result = ("", "no-auth")
    else:
        endpoint = "/repos/%s/releases/latest" % repo
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        data = None
        try:
            data = _http_json(endpoint, token) if token else _gh_json(endpoint)
        except urllib.error.HTTPError as error:
            result = ("", "release-http-%d" % error.code)
        except (OSError, ValueError, TypeError):
            result = ("", "release-network")
        else:
            if isinstance(data, dict) and data.get("tag_name"):
                result = (str(data["tag_name"]), "")
            else:
                result = ("", "release-missing")
    _cache[key] = (now, result[0], result[1])
    return result


def clear_cache():
    """測試或需要重新查詢時清空 runtime／latest／report cache。"""
    _cache.clear()
    _report_cache.clear()


def digest(cfg):
    """回傳本地 workflow 設定與檔案的變更摘要；不呼叫網路。"""
    entries = [["root", str(cfg.root), 0, 0]]
    config_path = cfg.root / ".changelog.toml"
    if config_path.is_file():
        stat = config_path.stat()
        entries.append(["config", stat.st_size, stat.st_mtime_ns, 0])
    else:
        entries.append(["config", 0, 0, 0])
    root = cfg.workflows
    if root and root.is_dir():
        paths = sorted(list(root.glob("*.yml")) + list(root.glob("*.yaml")))
        for path in paths:
            try:
                stat = path.stat()
            except OSError:
                continue
            else:
                entries.append(
                    [
                        path.relative_to(cfg.root).as_posix()
                        if path.is_relative_to(cfg.root)
                        else path.as_posix(),
                        stat.st_size,
                        stat.st_mtime_ns,
                    ]
                )
    # Local composite actions can change independently of workflow files.
    actions_root = cfg.root / ".github" / "actions"
    if actions_root.is_dir():
        local_paths = sorted(list(actions_root.rglob("action.yml")) + list(actions_root.rglob("action.yaml")))
        for path in local_paths:
            try:
                stat = path.stat()
            except OSError:
                continue
            else:
                entries.append([path.relative_to(cfg.root).as_posix(), stat.st_size, stat.st_mtime_ns])
    payload = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def classify(runtime, kind="action"):
    """把 runtime 轉成頁面狀態；未知值不猜測。"""
    if kind == "local":
        return "local"
    if kind == "docker":
        return "docker"
    if kind == "workflow":
        return "workflow"
    value = str(runtime or "").strip().lower()
    if value in EOL_NODES:
        return "eol"
    if value.startswith("node"):
        digits = value[4:]
        if digits.isdigit() and int(digits) >= 24:
            return "ok"
    if value in ("composite", "docker"):
        return "ok"
    return "unknown"


def _parse_uses(uses):
    """拆解 ``owner/repo[/path]@ref``；不支援的值回傳 kind=unknown。"""
    if uses.startswith("./"):
        path = uses[2:]
        # 本地 reusable workflow 是 workflow，不是可遞迴展開的 action。
        kind = (
            "workflow"
            if path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml"))
            else "local"
        )
        return {"kind": kind, "repo": "", "path": path, "ref": ""}
    if uses.startswith("docker://"):
        return {"kind": "docker", "repo": "", "path": uses[len("docker://") :], "ref": ""}
    if "@" not in uses:
        return {"kind": "unknown", "repo": "", "path": uses, "ref": ""}
    target, ref = uses.rsplit("@", 1)
    parts = target.split("/")
    if len(parts) < 2:
        return {"kind": "unknown", "repo": target, "path": "", "ref": ref}
    repo = "/".join(parts[:2])
    action_path = "/".join(parts[2:])
    kind = "workflow" if ".github/workflows/" in action_path else "action"
    return {"kind": kind, "repo": repo, "path": action_path, "ref": ref}


def _local_action_file(cfg, action_path):
    """把 ``./foo`` 解析成 repo 內的 action 定義檔；拒絕逃出 repo。"""
    try:
        base = (cfg.root / action_path).resolve()
        base.relative_to(cfg.root.resolve())
    except (OSError, ValueError):
        return None, "outside-root"
    if base.is_file():
        return base, ""
    if base.is_dir():
        for name in ("action.yml", "action.yaml"):
            candidate = base / name
            if candidate.is_file():
                return candidate, ""
    return None, "missing"


def _local_runtime(text):
    """從本地 action.yml 讀取 ``runs.using``，不猜測。"""
    match = re.search(r"^\s*using:\s*['\"]?([A-Za-z0-9_-]+)", text, re.MULTILINE)
    return match.group(1).lower() if match else ""


def _action_record(rel, line_no, uses, parsed):
    """建立單一 action 參照的資料列。"""
    return {
        "workflow": rel,
        "line": line_no,
        "uses": uses,
        "kind": parsed["kind"],
        "repo": parsed["repo"],
        "path": parsed["path"],
        "ref": parsed["ref"],
        "ref_kind": _ref_kind(parsed["ref"], parsed["kind"]),
        "local_path": "",
        "local_exists": False,
        "local_error": "",
        "latest": "",
        "latest_status": "unknown",
        "latest_reason": "",
        "runtime": "",
        "status": classify("", parsed["kind"]),
        "reason": "",
    }


def _scan_uses(cfg, data, rel, lines, depth, expanded, stack):
    """掃描一份 YAML 的 uses；local action 會遞迴讀取 action.yml。"""
    for line_no, line in enumerate(lines, 1):
        if line.lstrip().startswith("#"):
            continue
        match = _USES.match(line)
        if not match:
            continue
        uses = match.group(1).strip()
        if not uses:
            continue
        parsed = _parse_uses(uses)
        action = _action_record(rel, line_no, uses, parsed)
        data["actions"].append(action)
        if parsed["kind"] != "local":
            continue
        action["local_path"] = parsed["path"]
        action_file, error = _local_action_file(cfg, parsed["path"])
        if action_file is None:
            action["local_error"] = error
            action["reason"] = "local-" + error
            data["warnings"].append("本地 action 不存在：%s" % parsed["path"])
            continue
        action["local_exists"] = True
        action["local_path"] = (
            action_file.relative_to(cfg.root).as_posix()
            if action_file.is_relative_to(cfg.root)
            else action_file.as_posix()
        )
        try:
            text = action_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            action["local_error"] = "unreadable"
            action["reason"] = "local-unreadable"
            continue
        runtime = _local_runtime(text)
        action["runtime"] = runtime
        action["reason"] = "" if runtime else "using-missing"
        key = str(action_file)
        if key in stack:
            data["warnings"].append("本地 action 循環參照：%s" % action["local_path"])
            continue
        if depth >= MAX_LOCAL_DEPTH:
            data["warnings"].append("本地 action 巢狀過深：%s" % action["local_path"])
            continue
        if key in expanded:
            continue
        expanded.add(key)
        stack.add(key)
        action_rel = (
            action_file.relative_to(cfg.root).as_posix()
            if action_file.is_relative_to(cfg.root)
            else action_file.as_posix()
        )
        if action_rel not in data["files"]:
            data["files"].append(action_rel)
        _scan_uses(cfg, data, action_rel, text.splitlines(), depth + 1, expanded, stack)
        stack.discard(key)


def scan(cfg):
    """掃描 workflow 檔案；只做本地解析與 local action 展開，不呼叫網路。"""
    root = cfg.workflows
    data = {"files": [], "actions": [], "auth": _auth_mode(), "warnings": list(cfg.workflow_warnings)}
    if not root:
        return data
    paths = sorted(list(root.glob("*.yml")) + list(root.glob("*.yaml")))
    expanded = set()
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            data["warnings"].append("無法讀取 workflow：%s" % path)
            continue
        rel = path.relative_to(cfg.root).as_posix() if path.is_relative_to(cfg.root) else path.as_posix()
        data["files"].append(rel)
        _scan_uses(cfg, data, rel, lines, 0, expanded, set())
    return data


def enrich(cfg, data):
    """在 scan 結果上補 runtime；沒有認證或關閉時保留 unknown。"""
    if not cfg.workflow_runtime:
        for action in data["actions"]:
            if action["kind"] == "action":
                action["reason"] = "runtime-disabled"
        data["auth"] = "disabled"
    lookups = 0
    for action in data["actions"]:
        if action["kind"] not in ("action", "workflow"):
            continue
        if not action["repo"]:
            # 本地 reusable workflow 沒有 GitHub repo 可查。
            continue
        if action["kind"] == "action" and cfg.workflow_runtime:
            if lookups >= MAX_REMOTE_LOOKUPS:
                action["reason"] = "lookup-limit"
            else:
                lookups += 1
                runtime, reason = _runtime(action["repo"], action["path"], action["ref"])
                action["runtime"] = runtime
                action["status"] = classify(runtime, action["kind"])
                action["reason"] = reason
        if not cfg.workflow_latest:
            action["latest_reason"] = "latest-disabled"
            continue
        if lookups >= MAX_REMOTE_LOOKUPS:
            action["latest_reason"] = "lookup-limit"
            continue
        lookups += 1
        latest, latest_reason = _latest_release(action["repo"])
        action["latest"] = latest
        action["latest_reason"] = latest_reason
        action["latest_status"] = _compare_release(action["ref"], action["ref_kind"], latest)
    return data


def report(cfg):
    key = (digest(cfg), cfg.workflow_runtime, cfg.workflow_latest)
    now = time.monotonic()
    cached = _report_cache.get(key)
    if cached and now - cached[0] < CACHE_TTL:
        return cached[1]
    data = scan(cfg)
    enrich(cfg, data)
    data["summary"] = {
        status: sum(1 for action in data["actions"] if action["status"] == status)
        for status in ("ok", "eol", "unknown", "local", "docker", "workflow")
    }
    if len(_report_cache) >= REPORT_CACHE_MAX:
        _report_cache.pop(next(iter(_report_cache)))
    _report_cache[key] = (now, data)
    return data


def _status_text(status):
    key = {
        "ok": "workflows.ok",
        "eol": "workflows.eol",
        "unknown": "workflows.unknown",
        "local": "workflows.local",
        "docker": "workflows.docker",
        "workflow": "workflows.workflow",
    }.get(status, "workflows.unknown")
    return i18n.t(key)


def _kind_text(kind):
    key = "workflows.kind.%s" % kind
    return i18n.t(key)


def _update_text(status):
    key = "workflows.update.%s" % status
    return i18n.t(key)


def _source_link(action):
    repo = action.get("repo") or ""
    ref = action.get("ref") or ""
    if not repo or not ref:
        return _esc(action.get("uses") or "")
    url = "https://github.com/%s/tree/%s" % (repo, urllib.parse.quote(ref, safe=""))
    releases = "https://github.com/%s/releases" % repo
    return '<a href="%s" rel="noopener">%s</a> <a class="wf-releases" href="%s" rel="noopener">%s</a>' % (
        _esc(url),
        _esc(action.get("uses") or ""),
        _esc(releases),
        _esc(i18n.t("workflows.releases")),
    )


def render(data):
    """把 workflow 掃描結果轉成唯讀 HTML（動態與靜態共用）。"""
    actions = data.get("actions") or []
    summary = data.get("summary") or {}
    parts = ['<section class="workflow-summary">']
    parts.append(
        '<span class="muted">%s</span>'
        % _esc(
            i18n.t(
                "workflows.summary",
                actions=len(actions),
                eol=summary.get("eol", 0),
                unknown=summary.get("unknown", 0),
            )
        )
    )
    if data.get("auth") == "none":
        parts.append(
            '<p class="docwarn" data-i18n="workflows.no_auth">%s</p>' % _esc(i18n.t("workflows.no_auth"))
        )
    elif data.get("auth") == "disabled":
        parts.append(
            '<p class="muted" data-i18n="workflows.runtime_disabled">%s</p>'
            % _esc(i18n.t("workflows.runtime_disabled"))
        )
    for warning in data.get("warnings") or []:
        parts.append('<p class="docwarn">%s</p>' % _esc(warning))
    parts.append("</section>")
    if not actions:
        parts.append('<p class="empty" data-i18n="workflows.empty">%s</p>' % _esc(i18n.t("workflows.empty")))
        return "\n".join(parts)
    parts.append('<div class="workflow-table-wrap"><table class="workflow-table">')
    parts.append(
        "<thead><tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr></thead><tbody>"
        % (
            _esc(i18n.t("workflows.file")),
            _esc(i18n.t("workflows.action")),
            _esc(i18n.t("workflows.ref")),
            _esc(i18n.t("workflows.runtime")),
            _esc(i18n.t("workflows.latest")),
            _esc(i18n.t("workflows.status")),
        )
    )
    for action in actions:
        runtime = action.get("runtime") or "—"
        reason = action.get("reason") or ""
        title = (' title="%s"' % _esc(reason)) if reason else ""
        latest = action.get("latest") or ""
        latest_status = action.get("latest_status") or "unknown"
        latest_reason = action.get("latest_reason") or ""
        latest_title = (' title="%s"' % _esc(latest_reason)) if latest_reason else ""
        latest_html = (
            "<code>%s</code><br>" % _esc(latest) if latest else ""
        ) + '<span class="wf-badge wf-update-%s"%s>%s</span>' % (
            _esc(latest_status),
            latest_title,
            _esc(_update_text(latest_status)),
        )
        ref_kind = action.get("ref_kind") or _ref_kind(action.get("ref"), action.get("kind"))
        parts.append(
            "<tr>"
            "<td><code>%s:%d</code></td>"
            "<td>%s</td>"
            '<td><code>%s</code><br><span class="wf-kind">%s</span></td>'
            "<td><code>%s</code></td>"
            "<td>%s</td>"
            '<td><span class="wf-badge wf-%s"%s>%s</span></td>'
            "</tr>"
            % (
                _esc(action.get("workflow")),
                action.get("line", 0),
                _source_link(action),
                _esc(action.get("ref") or "—"),
                _esc(_kind_text(ref_kind)),
                _esc(runtime),
                latest_html,
                _esc(action.get("status") or "unknown"),
                title,
                _esc(_status_text(action.get("status") or "unknown")),
            )
        )
    parts.append("</tbody></table></div>")
    return "\n".join(parts)
