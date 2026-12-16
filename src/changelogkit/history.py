"""ChangeHistory 資料層。

負責 ``Docs/ChangeHistory.md`` 的解析、組版與讀寫。網頁與 CLI 皆透過這裡
存取資料，因此調整資料格式時只需改動本模組。

資料格式（最新在最上面）::

    ## YYYY.MM.DD HH:MM 一句話標題
    **類型**: 修復 · **檔案**: `a/b.swift`
    ### 問題 - 摘要
    ...
    ### 根因 - 摘要
    ...
    ### 修改 - 核心手法
    - 其他改動
    **相關文件**: [說明](development/notes.md) · [另一份](../guide.md)
    ---

相對連結以本檔所在目錄為基準（與 GitHub 相同）：前端渲染時改寫成站內連結。
"""

import re
import subprocess
from datetime import date, datetime

from . import config


def _history():
    """目前的變更歷史檔路徑（由 .changelog.toml 或預設值決定）。"""
    return config.load().history


# 標題行：## YYYY.MM.DD [HH:MM] 標題（時間可省略，舊資料相容）。
DATE_RE = re.compile(r"^##\s+(\d{4})\.(\d{2})\.(\d{2})(?:\s+(\d{1,2}:\d{2}))?\s+(.*)$")


# ─────────────────────────── 解析 ───────────────────────────


def strip_comments(text):
    """移除 HTML 註解（``<!-- ... -->``），避免註解內的 ``## `` 被當成標題。"""
    return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)


def parse_entries(text=None):
    """回傳 ``list[dict(date, time, title, raw)]``，順序即檔案順序（新→舊）。

    ``raw`` 為該筆完整 markdown（不含尾端 ---- 之後的內容），供編輯與呈現。
    """
    text = read_history() if text is None else text
    lines = strip_comments(text).splitlines()
    heads = _heading_indices(lines)
    entries = []
    for k, start in enumerate(heads):
        end = heads[k + 1] if k + 1 < len(heads) else len(lines)
        raw = "\n".join(lines[start:end]).rstrip()
        m = DATE_RE.match(lines[start].rstrip())
        if m:
            entries.append(
                {
                    "date": "%s.%s.%s" % (m.group(1), m.group(2), m.group(3)),
                    "time": m.group(4) or "",
                    "title": m.group(5).strip(),
                    "raw": raw,
                }
            )
        else:
            entries.append({"date": None, "time": "", "title": lines[start][3:].strip(), "raw": raw})
    return entries


def read_history():
    """讀取變更歷史檔；不存在時回傳空字串（以「尚無紀錄」呈現，而非中断）。"""
    path = _history()
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _heading_indices(lines):
    """真實（非註解／程式碼區塊內）的紀錄標題索引。

    只有 ``## YYYY.MM.DD`` 才是紀錄邊界；內文若出現 ``## 子標題``，
    不能被當成另一筆紀錄。完全沒有日期標題的舊檔才 fallback 到所有
    ``##``，讓 ``backfill`` 仍有機會補日期。
    """
    dated, all_heads = [], []
    fence, in_comment = False, False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fence = not fence
            continue
        if fence:
            continue
        if "<!--" in line:
            in_comment = True
        if in_comment:
            if "-->" in line:
                in_comment = False
            continue
        if line.startswith("## "):
            all_heads.append(i)
            if DATE_RE.match(line.rstrip()):
                dated.append(i)
    return dated or all_heads


# ─────────────────────────── 組版 ───────────────────────────


# markdownlint MD026 定義的標題結尾標點（實測不含「、」「…」「—」）。
_HEADING_TRAILING_PUNCT = ".,;:!?。，；：！？"


def _heading_text(text):
    """把文字整理成可放進 Markdown 標題的形式。

    只移除標題末尾會被 markdownlint MD026 判錯的標點；內文與條列不動。
    若整段文字只有標點，則保留原字串，避免產生空標題。
    """
    value = str(text or "").strip()
    return value.rstrip(_HEADING_TRAILING_PUNCT).rstrip() or value


def _summary_body(text):
    """把多行文字拆成 (摘要, 其餘內文)；摘要取第一個非空行。

    摘要會成為 ``### 問題 - <摘要>`` / ``### 根因 - <摘要>`` 標題的一部分，
    因此必須是能區分各筆紀錄的短句，避免 markdownlint MD024（重複標題）；
    標題末尾的標點也會移除，避免 MD026。
    """
    text = (text or "").strip()
    if not text:
        return "", ""
    parts = text.splitlines()
    return _heading_text(parts[0]), "\n".join(parts[1:]).strip()


_HEADING_LINE = re.compile(r"^(#{1,6})(\s+.*)$")
_FENCE_LINE = re.compile(r"^\s*(```|~~~)")


def _normalize_body(text):
    """把使用者內文中的標題降階到 ``###``，避免被解析成新紀錄。

    紀錄本身是 ``##``；內文的 ``#``／``##`` 若原樣寫入，會和下一筆紀錄
    同層，網頁與 CLI 都會把它們當成獨立紀錄。這裡只處理非程式碼區塊內的
    標題，並補上標題前後空行（markdownlint MD022）。
    """
    lines = str(text or "").splitlines()
    out, fence = [], None
    for line in lines:
        fence_match = _FENCE_LINE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            out.append(line)
            continue
        if fence is None:
            heading = _HEADING_LINE.match(line)
            if heading:
                if out and out[-1].strip():
                    out.append("")
                out.append("#" * max(3, len(heading.group(1))) + heading.group(2))
                out.append("")
                continue
        out.append(line)

    # 收斂連續空行（程式碼區塊內保留原樣）。
    cleaned, fence, blank = [], None, 0
    for line in out:
        fence_match = _FENCE_LINE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
        if fence is None and line.strip() == "":
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def _norm_refs(refs):
    """把相關文件正規化為字串清單（接受 list 或每行一筆的字串）。"""
    if not refs:
        return []
    if isinstance(refs, str):
        refs = refs.splitlines()
    return [str(r).strip() for r in refs if str(r).strip()]


def build_block(
    date_str,
    title,
    type_,
    file_,
    problem="",
    root_cause="",
    changes=None,
    refs="",
    time_str="",
    change_detail="",
):
    """把表單欄位組成一段 markdown 紀錄區塊（不含尾端分隔線之外的空行正規化）。"""
    if isinstance(changes, str):
        changes = changes.splitlines()
    changes = [c.strip() for c in (changes or []) if c and c.strip()]
    refs = _norm_refs(refs)
    head_title = _heading_text(title)
    head = "## %s %s" % (date_str, head_title)
    if time_str:
        head = "## %s %s %s" % (date_str, time_str, head_title)
    lines = [head, ""]
    meta = "**類型**: %s" % (type_ or "修復")
    if file_:
        meta += " · **檔案**: `%s`" % file_
    lines += [meta, ""]
    # 問題 / 根因：第一行當標題摘要，其後為詳述。
    for label, text in (("問題", problem), ("根因", root_cause)):
        summary, body = _summary_body(text)
        if not summary:
            continue
        lines.append("### %s - %s" % (label, summary))
        if body:
            lines += ["", _normalize_body(body)]
        lines.append("")
    # 修改：第一項當標題摘要，其餘為條列；細節另成一段。
    detail = _normalize_body(change_detail)
    if changes:
        summary, rest = _heading_text(changes[0]), changes[1:]
        lines.append("### 修改 - %s" % summary)
        if detail:
            lines += ["", detail]
        if rest:
            lines.append("")
            lines += ["- %s" % c for c in rest]
        lines.append("")
    elif detail:
        lines += ["### 修改", "", detail, ""]
    if refs:
        if len(refs) == 1:
            lines.append("**相關文件**: %s" % refs[0])
        else:
            # 多筆時逐行條列，避免原始檔出現一大長行；
            # 標籤行與清單之間保留空行（markdownlint MD032）。
            lines.append("**相關文件**:")
            lines.append("")
            lines.extend("- %s" % r for r in refs)
    while lines and lines[-1] == "":
        lines.pop()
    lines += ["", "---", ""]
    return "\n".join(lines)


# ─────────────────────────── 寫入 ───────────────────────────

_H1 = "# ChangeHistory"


def _ensure_h1(lines):
    """確保內容以 top-level 標題開頭（markdownlint MD041）；已有則原樣回傳。"""
    for line in lines:
        if line.strip() == "":
            continue
        return lines if line.startswith("# ") else [_H1, ""] + lines
    return [_H1, ""] + lines


def _write(lines):
    """把行陣列寫回變更歷史檔，正規化結尾換行；父目錄不存在就建立。"""
    path = _history()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(_ensure_h1(lines)).rstrip() + "\n", encoding="utf-8")


def insert_block(block):
    """把新區塊插到第一筆紀錄之前（維持最新在上）。"""
    lines = read_history().splitlines()
    heads = _heading_indices(lines)
    at = heads[0] if heads else len(lines)
    new = lines[:at] + block.splitlines() + [""] + lines[at:]
    _write(new)


def _entry_range(heads, lines, i):
    """回傳第 i 筆的 (start, end)；越界時拋 IndexError。"""
    if not (0 <= i < len(heads)):
        raise IndexError("編號超出範圍")
    start = heads[i]
    end = heads[i + 1] if i + 1 < len(heads) else len(lines)
    return start, end


def update_entry(i, raw):
    """以新的 markdown 內容取代第 i 筆。"""
    lines = read_history().splitlines()
    heads = _heading_indices(lines)
    start, end = _entry_range(heads, lines, i)
    repl = raw.rstrip().splitlines()
    if i + 1 < len(heads):  # 後面還有下一筆 → 補回分隔空行
        repl.append("")
    _write(lines[:start] + repl + lines[end:])


def delete_entry(i):
    """刪除第 i 筆，並收斂多餘空行。"""
    lines = read_history().splitlines()
    heads = _heading_indices(lines)
    start, end = _entry_range(heads, lines, i)
    new = lines[:start] + lines[end:]
    out, blank = [], 0
    for line in new:
        blank = blank + 1 if line.strip() == "" else 0
        if blank <= 2:
            out.append(line)
    _write(out)


# ─────────────────────────── Git 輔助 ───────────────────────────


def git_changed_files():
    """目前工作區已修改（含未追蹤、未忽略）的檔案清單；失敗時回傳空清單。"""
    try:
        r1 = subprocess.run(
            ["git", "-C", str(config.load().root), "diff", "--name-only"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        ).stdout
        r2 = subprocess.run(
            ["git", "-C", str(config.load().root), "ls-files", "--others", "--exclude-standard"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        ).stdout
        files = [f.strip() for f in (r1 + "\n" + r2).splitlines() if f.strip()]
        return sorted(set(files))
    except Exception:
        return []


# ─────────────────────────── CLI 用的便利函式 ───────────────────────────


def now_parts():
    """回傳 (預設日期字串, 預設時間字串)，格式 YYYY.MM.DD 與 HH:MM。"""
    n = datetime.now()
    return n.strftime("%Y.%m.%d"), n.strftime("%H:%M")


def today_str():
    """今天的 YYYY.MM.DD。"""
    return date.today().strftime("%Y.%m.%d")
