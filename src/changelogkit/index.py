"""開發索引：唯讀 Git／文件／宣告索引。

提供功能清單（features.json）、原始碼宣告定位（文字掃描，非 Swift AST）、
Markdown 文件內容與近期 Git 改動。功能語意由版本控管的清單提供，程式只做
定位與呈現，不推測語意。

所有 HTTP 回應皆由 :func:`route` 產生，供 :mod:`changelog.server` 轉接；頁面
資產（HTML／CSS／JS）由 :mod:`changelog.assets` 載入。
"""

import glob
import html
import json
import os
import re
import subprocess
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs

from . import apidocs, assets, config, docs as docmeta, i18n, workflows
from .globs import regex as _glob_re
from .scanners import SUPPORTED_LANGUAGES, SUPPORTED_SUFFIXES, scan_symbols
from .scanners.common import link


def roots():
    """索引來源位置（由 .changelog.toml 的 sources 決定；不存在的路徑略過）。"""
    return {s.name: s.path for s in config.load().sources if s.path.is_dir()}


def default_repo():
    """未指定 repo 時使用的來源名稱（第一個設定的來源）。"""
    return config.load().sources[0].name


def rel_path(path):
    """路徑相對於 repo root 的正規化相對路徑；不在 root 內或無法解析時回 None。

    供前端把「文件內相對連結」以該文件所在目錄為基準改寫成站內連結。
    """
    if path is None:
        return None
    root = config.load().root.resolve()
    try:
        resolved = Path(path).resolve()
        return resolved.relative_to(root).as_posix()
    except (OSError, ValueError):
        return None


def git(root, *args):
    """固定參數呼叫 Git；不透過 shell，失敗明確回報。"""
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, encoding="utf-8", errors="replace", timeout=30
    )
    if result.returncode:
        raise ValueError("無法讀取 Git 資訊：" + result.stderr[:200])
    return result.stdout


def files(root):
    """索引版本控管的原始碼／Markdown；依設定套用 ``include``／``exclude`` glob。

    ``include`` 可納入被 ``.gitignore`` 忽略者（例如特定 ``node_modules`` 套件的 ``.d.ts``）；
    ``exclude`` 可排除建置產物（例如 ``**/dist/**``）。
    """
    cfg = config.load()
    suffixes = SUPPORTED_SUFFIXES + (".md",)

    def wanted(rel):
        return (
            rel and Path(rel).suffix in suffixes and not any(part.startswith(".") for part in Path(rel).parts)
        )

    paths = git(root, "ls-files", "--cached", "--others", "--exclude-standard", "-z").split("\0")
    found = {p for p in paths if wanted(p)}
    for pattern in cfg.include:
        for path in glob.iglob(str(Path(root) / pattern), recursive=True):
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if wanted(rel):
                found.add(rel)
    if cfg.exclude:
        excluded = [_glob_re(p) for p in cfg.exclude]
        found = {p for p in found if not any(r.match(p) for r in excluded)}
    return sorted(found)


def safe_file(repo, name):
    """檔案檢視僅允許索引內檔案，並阻擋路徑穿越及連到根目錄外的 symlink。"""
    if not name:
        raise ValueError("未指定檔案路徑")
    root = roots().get(repo)
    if root is None:
        raise ValueError("來源 %r 不存在（可用：%s）" % (repo, "、".join(roots()) or "無"))
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("檔案在來源根目錄外：%s" % name)
    if not path.is_file():
        raise ValueError("檔案不存在：%s" % name)
    if path.stat().st_size > 2_000_000:
        raise ValueError("檔案超過 2 MB，無法在瀏覽器檢視：%s" % name)
    if name not in files(root):
        suffix = Path(name).suffix.lower()
        if suffix and suffix not in SUPPORTED_SUFFIXES and suffix != ".md":
            raise ValueError("副檔名 %s 不在索引範圍（僅原始碼與 Markdown）：%s" % (suffix, name))
        raise ValueError("檔案未納入索引（可能被 .gitignore／exclude 排除，或不在 source 內）：%s" % name)
    return path


def validate():
    """驗證功能清單（存在才檢查）：``name`` 必填、``id`` 可省（預設取 name）、``files``/``docs`` 可省。

    其餘欄位一律原樣保留——「功能」分頁採通用 key-value 渲染，不綁定任何特定 schema，
    所以每個 repo 都能用自己的欄位（例如 platform／status）。
    """
    features = config.load().features
    if features is None or not features.exists():
        return []
    raw = json.loads(features.read_text(encoding="utf-8"))
    # 支援兩種形式：純陣列；或 { "labels": {...}, "features": [...] }（全域欄位標籤）。
    if isinstance(raw, dict):
        catalog, global_labels = raw.get("features") or [], raw.get("labels") or {}
    else:
        catalog, global_labels = raw, {}
    repo = default_repo()
    seen = set()
    result = []
    for feature in catalog:
        name = feature.get("name")
        if not name:
            raise ValueError("功能缺少欄位：name")
        fid = feature.get("id") or name
        if fid in seen:
            raise ValueError("重複功能 ID：" + fid)
        seen.add(fid)
        for path in list(feature.get("files") or []) + list(feature.get("docs") or []):
            try:
                safe_file(repo, path)
            except ValueError as error:
                raise ValueError("功能「%s」：%s" % (name, error)) from error
        item = dict(feature)
        item["id"] = fid
        item.setdefault("summary", "")
        item["labels"] = {**global_labels, **(feature.get("labels") or {})}
        item["files"] = list(feature.get("files") or [])
        item["docs"] = list(feature.get("docs") or [])
        result.append(item)
    return result


# ── 近期改動與差異 ────────────────────────────────────────────
# 提交欄位以 ASCII 控制字元分隔，避免標題含空白／符號時解析歧義。
_COMMIT_RS = "\x1e"  # 每筆提交的開頭（record separator）
_COMMIT_US = "\x1f"  # hash／時間／標題之間（unit separator）
_REV_RE = re.compile(r"^[0-9a-fA-F]{4,40}$")
MAX_DIFF = 400_000  # 單次差異回應上限（字元）


def _parse_commits(raw):
    """把 ``git log --format=%x1e… --name-only`` 解析成結構化提交清單。"""
    commits = []
    for chunk in raw.split(_COMMIT_RS):
        chunk = chunk.strip("\n")
        if not chunk:
            continue
        lines = chunk.split("\n")
        parts = lines[0].split(_COMMIT_US)
        if len(parts) < 3:
            continue
        commits.append(
            {
                "hash": parts[0],
                "date": parts[1],
                "subject": parts[2],
                "files": [ln.strip() for ln in lines[1:] if ln.strip()],
            }
        )
    return commits


def _safe_pathspec(name):
    """diff 用的路徑：擋絕對路徑、``..``、反斜線與開頭 ``-``（避免被當成 Git 選項）。"""
    name = (name or "").strip()
    if not name or name.startswith(("-", "/", "\\")) or "\\" in name:
        raise ValueError("不允許的路徑")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        raise ValueError("不允許的路徑")
    return "/".join(parts)


def diff(repo, rev=None, path=None, worktree=False):
    """回傳某次提交（或工作區 ``git diff HEAD``）的差異文字；過大時截斷並標記。"""
    root = roots().get(repo)
    if root is None:
        raise ValueError("未知來源")
    if worktree or not rev:
        args = ["diff", "--no-color", "HEAD"]
    else:
        if not _REV_RE.match(rev):
            raise ValueError("無效的提交")
        args = ["show", "--no-color", "--format=medium", rev]
    if path:
        args += ["--", _safe_pathspec(path)]
    text = git(root, *args)
    truncated = len(text) > MAX_DIFF
    return {"diff": text[:MAX_DIFF] if truncated else text, "truncated": truncated, "empty": not text.strip()}


def _locked_packages():
    """根目錄 Package.resolved 的鎖定套件（v1 為 object.pins，v2/v3 為頂層 pins）。"""
    try:
        lock = json.loads((config.load().root / "Package.resolved").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    pins = lock.get("pins") or lock.get("object", {}).get("pins", [])
    return [{"identity": p.get("identity"), "revision": (p.get("state") or {}).get("revision")} for p in pins]


# 可「容納成員」的型別種類（成員依縮排收進所屬型別）。
_TYPE_KINDS = {
    "class",
    "struct",
    "interface",
    "enum",
    "protocol",
    "actor",
    "trait",
    "object",
    "extension",
    "namespace",
    "module",
    "impl",
    "type",
    "union",
    "record",
}


def _nest(symbols, lines):
    """依縮排把成員收進所屬型別：回傳頂層符號，型別符號帶 ``members``（遞迴）。

    作法：符號依行號排序；用堆疊追蹤「目前所在的型別」——某符號若比堆疊頂端縮排更深，
    且頂端是型別，就是它的成員；否則為頂層。縮排由該符號所在行的前置空白推得。
    """
    for sym in symbols:
        line = lines[sym["line"] - 1] if 0 <= sym["line"] - 1 < len(lines) else ""
        sym["_depth"] = len(line) - len(line.lstrip())
    top, stack = [], []
    for sym in symbols:
        depth = sym.pop("_depth", 0)
        while stack and depth <= stack[-1][1]:
            stack.pop()
        if stack and stack[-1][0].get("kind") in _TYPE_KINDS:
            stack[-1][0].setdefault("members", []).append(sym)
        else:
            top.append(sym)
        stack.append((sym, depth))
    return top


def iter_symbols(symbols):
    """走訪含巢狀成員的全部符號（depth-first）。"""
    for sym in symbols:
        yield sym
        yield from iter_symbols(sym.get("members", []))


_IMPL_SUFFIXES = (".js", ".mjs", ".cjs")


def _module_key(name):
    """同目錄、同模組的 key：``foo.d.ts`` 與 ``foo.js`` 都回 ``("dir", "foo")``。"""
    path = PurePosixPath(str(name))
    base = path.name
    if base.endswith(".d.ts"):
        return str(path.parent), base[:-5]
    for suffix in _IMPL_SUFFIXES:
        if base.endswith(suffix):
            return str(path.parent), base[: -len(suffix)]
    return None


def _dedupe_declarations(symbols):
    """同模組同名同種類的 ``.d.ts``／``.js`` 卡片只留 ``.d.ts``。

    ``.d.ts`` 有該符號才省略實作卡片；沒宣告到的實作仍保留。
    """
    declared = set()
    for sym in symbols:
        if str(sym.get("file", "")).endswith(".d.ts"):
            module = _module_key(sym.get("file"))
            if module:
                declared.add((sym.get("repo"), module[0], module[1], sym.get("name"), sym.get("kind")))
    if not declared:
        return symbols
    out = []
    for sym in symbols:
        if str(sym.get("file", "")).endswith(_IMPL_SUFFIXES):
            module = _module_key(sym.get("file"))
            if (
                module
                and (sym.get("repo"), module[0], module[1], sym.get("name"), sym.get("kind")) in declared
            ):
                continue
        out.append(sym)
    return out


def _document_entry(repo, root, name):
    """讀取單一 Markdown 文件（給 snapshot 與 docs CLI 共用）；不可讀回 None。"""
    try:
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()) or path.stat().st_size > 2_000_000:
            return None
        text = path.read_text(encoding="utf-8", errors="replace")
    except (ValueError, OSError):
        return None
    return {"name": name, "repo": repo, "url": link(repo, name), "text": text[:100000]}


def documents():
    """只回傳所有 Markdown 文件（不做 Git log／符號掃描）；供 ``docs --check`` 用。"""
    result = []
    for repo, root in roots().items():
        for name in files(root):
            if name.endswith(".md"):
                entry = _document_entry(repo, root, name)
                if entry:
                    result.append(entry)
    return result


def snapshot():
    """即時取得版本和近期提交；不把 Git 修改檔案推測成新增功能。"""
    recent = config.load().recent_commits
    feature_error = ""
    try:
        features = validate()
    except ValueError as error:
        features = []
        feature_error = str(error)
    data = {
        "features": features,
        "featureError": feature_error,
        "repos": [],
        "symbols": [],
        "documents": [],
        "languages": SUPPORTED_LANGUAGES,
        "recentCommits": recent,
        "apiWarnings": config.load().api_warnings,
    }
    for repo, root in roots().items():
        data["repos"].append(
            {
                "name": repo,
                "head": git(root, "rev-parse", "HEAD").strip(),
                "changes": git(root, "status", "--short"),
                "commits": _parse_commits(
                    git(
                        root,
                        "log",
                        "-%d" % recent,
                        "--date=iso-strict",
                        "--format=%x1e%h%x1f%ad%x1f%s",
                        "--name-only",
                    )
                ),
            }
        )
        for name in files(root):
            if name.endswith(".md"):
                entry = _document_entry(repo, root, name)
                if entry:
                    data["documents"].append(entry)
                continue
            try:
                path = (root / name).resolve()
                if not path.is_relative_to(root.resolve()) or path.stat().st_size > 2_000_000:
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                continue
            data["symbols"].extend(_nest(scan_symbols(text, repo, name), text.splitlines()))
    # 同模組的 .d.ts 與 .js 宣告只留一份（偏好 .d.ts）。
    data["symbols"] = _dedupe_declarations(data["symbols"])
    # 文件分類（群組／標題／備註）；設定問題以警告回傳，不中斷索引。
    data["documents"], data["docGroups"], data["docWarnings"] = docmeta.resolve(data["documents"])
    data["lockedPackages"] = _locked_packages()
    # 前端渲染 markdown 時所需的「來源文件脈絡」（相對連結的基準目錄）。
    cfg = config.load()
    data["contexts"] = {
        "features": {"repo": default_repo(), "path": rel_path(cfg.features) or ""},
        "history": {"repo": default_repo(), "path": rel_path(cfg.history) or ""},
    }
    return data


def todo_link():
    """有 TODO 檔就回傳導覽列連結；沒有任務項目時由 ``/todo`` 頁說明格式。"""
    cfg = config.load()
    if not cfg.todo or not cfg.todo.is_file():
        return ""
    return '<a href="/todo" data-i18n="nav.todo">%s</a>' % html.escape(i18n.t("nav.todo"))


def api_nav():
    """有設定 API 文件站時回傳導覽列項目（動態頁使用站根絕對路徑）。"""
    return apidocs.nav_html(config.load().api, "/")


def workflows_link():
    """有 workflow 目錄時回傳健康檢查頁連結。"""
    cfg = config.load()
    if not cfg.workflows:
        return ""
    return '<a href="/workflows" data-i18n="nav.workflows">%s</a>' % html.escape(i18n.t("nav.workflows"))


def workflows_page():
    """動態 workflow 健康檢查頁；runtime 查詢失敗不影響頁面。"""
    cfg = config.load()
    data = workflows.report(cfg)
    return assets.render(
        "workflows.html",
        title=html.escape(cfg.title),
        project=html.escape(cfg.project),
        content=workflows.render(data),
        hint=html.escape(i18n.t("workflows.hint")),
        project_title=html.escape(cfg.project),
        todo_link=todo_link(),
        api_nav=api_nav(),
        workflow_digest=json.dumps(workflows.digest(cfg)),
        i18n_json=json.dumps(i18n.js_dict(), ensure_ascii=False),
        **i18n.subs(),
    )


def _file_page(repo, name, line):
    """組出檔案檢視頁（含行號、目標行與語法上色用的 .code 容器）。"""
    source = safe_file(repo, name).read_text(encoding="utf-8", errors="replace")
    content = "".join(
        '<span class="ln" id="L%d"><a class="no" href="#L%d">%5d</a>'
        '<span class="code">%s</span></span>' % (i, i, i, html.escape(text))
        for i, text in enumerate(source.splitlines(), 1)
    )
    return assets.render(
        "file.html",
        title=html.escape(name),
        repo=html.escape(repo),
        path=html.escape(name),
        line=str(line),
        content=content,
        project=html.escape(config.load().project),
        todo_link=todo_link(),
        api_nav=api_nav(),
        i18n_json=json.dumps(i18n.js_dict(), ensure_ascii=False),
        **i18n.subs(),
    )


def route(path, query):
    """回傳 (HTTP 狀態, 內容, MIME)，由既有本機工具提供服務。"""
    try:
        if path == "/development":
            return (
                200,
                assets.render(
                    "dev.html",
                    i18n_json=json.dumps(i18n.js_dict(), ensure_ascii=False),
                    project=html.escape(config.load().project),
                    todo_link=todo_link(),
                    api_nav=api_nav(),
                    workflows_link=workflows_link(),
                    **i18n.subs(),
                ),
                "text/html; charset=utf-8",
            )
        if path == "/development/data":
            return 200, json.dumps(snapshot(), ensure_ascii=False), "application/json; charset=utf-8"
        if path == "/development/file":
            values = parse_qs(query)
            repo = values.get("repo", [default_repo()])[0]
            name = values.get("path", [""])[0]
            line_arg = values.get("line", [""])[0]
            line = int(line_arg) if line_arg.isdigit() else 0
            return 200, _file_page(repo, name, line), "text/html; charset=utf-8"
        if path == "/development/diff":
            values = parse_qs(query)
            repo = values.get("repo", [default_repo()])[0]
            rev = values.get("hash", [""])[0]
            name = values.get("path", [""])[0]
            worktree = values.get("worktree", ["0"])[0] in ("1", "true", "yes")
            return (
                200,
                json.dumps(diff(repo, rev, name, worktree), ensure_ascii=False),
                "application/json; charset=utf-8",
            )
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        return 400, json.dumps({"error": str(error)}, ensure_ascii=False), "application/json; charset=utf-8"
    return 404, "找不到頁面", "text/plain; charset=utf-8"


if __name__ == "__main__":
    print("功能索引驗證通過：", len(validate()), "項")
