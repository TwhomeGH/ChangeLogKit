/* 開發索引：功能／API 宣告／文件／近期改動。資料來自 /development/data。 */
const $ = (s) => document.querySelector(s);
let data = null, tab = "features", lang = "", kind = "", group = "file", docGroup = "";
let rows = [], shown = 0, lastGroup = null;   /* 目前篩選結果與已渲染進度（lazy） */
const CHUNK = 80;                              /* 每次追加渲染的筆數 */
const STORE = "changelogkit.devstate";         /* localStorage：記住分頁／篩選／分組 */

const LABELS = {
  features: "tab.features",
  symbols: "tab.symbols",
  documents: "tab.documents",
  repos: "tab.repos",
};

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

/* 行內 markdown（用於註釋、摘要）：跳脫後套用 code/bold/link；連結經 resolve 改寫。 */
function mdInline(s, resolve) {
  const r = resolve || ((h) => h);
  s = esc(s);
  s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_m, label, href) =>
    `<a href="${r(href)}" target="_blank" rel="noopener">${label}</a>`);
  return s;
}

/* 功能摘要的連結以功能清單檔所在目錄為基準改寫（來源脈絡來自 /development/data）。 */
function featureResolve() {
  const c = (data && data.contexts && data.contexts.features) || {};
  return window.markdownResolver(c.repo, c.path);
}

function kindOf(name) {
  const m = name.match(/\b(func|struct|class|enum|protocol|actor)\b/);
  return m ? m[1] : "decl";
}

/* 功能清單的檔案／文件一定屬於預設來源（features.json 驗證時用的 repo），
   不要寫死 "app"；多來源或自訂來源名時才不會連錯。 */
function links(items) {
  const context = (data && data.contexts && data.contexts.features) || {};
  const repo = context.repo || "app";
  return items.map((p) =>
    `<a href="/development/file?repo=${encodeURIComponent(repo)}&path=${encodeURIComponent(p)}">${esc(p)}</a>`).join("");
}

/* ── 記住上次瀏覽狀態（分頁／語言／種類／分組） ── */

function saveState() {
  try { localStorage.setItem(STORE, JSON.stringify({ tab, lang, kind, group, docGroup })); } catch (e) { /* 私密模式等 */ }
}

function loadState() {
  try {
    const s = JSON.parse(localStorage.getItem(STORE) || "{}");
    if (LABELS[s.tab]) tab = s.tab;
    if (typeof s.lang === "string") lang = s.lang;
    if (typeof s.kind === "string") kind = s.kind;
    if (typeof s.docGroup === "string") docGroup = s.docGroup;
    if (s.group === "file" || s.group === "none") group = s.group;
  } catch (e) { /* 壞資料就忽略 */ }
}

/* ── 近期改動：提交卡片與 lazy 差異 ── */

function commitCard(repo, c) {
  const files = (c.files || []).map((f) =>
    `<a class="cfile" href="#" data-repo="${esc(repo)}" data-hash="${esc(c.hash)}" data-path="${esc(f)}">${esc(f)}</a>`
  ).join("");
  const when = (c.date || "").slice(0, 16).replace("T", " ");
  return `<div class="commit" data-repo="${esc(repo)}" data-hash="${esc(c.hash)}">` +
    `<button class="commit-head" type="button"><span class="commit-top"><code class="hash">${esc(c.hash)}</code>` +
    `<span class="when">${esc(when)}</span></span>` +
    `<span class="subject">${esc(c.subject)}</span></button>` +
    `<div class="commit-files">${files || `<span class="muted">${CK_T("dev.no_files")}</span>`}</div>` +
    `<div class="diff" hidden></div></div>`;
}

function diffLineClass(l) {
  if (l.startsWith("@@")) return "d-hunk";
  if (l.startsWith("+++") || l.startsWith("---") || l.startsWith("diff --git")) return "d-file";
  if (l.startsWith("+")) return "d-add";
  if (l.startsWith("-")) return "d-del";
  if (/^(index |new file|deleted file|similarity|rename |old mode|new mode|Binary files)/.test(l) ||
      l.startsWith("\\ No newline")) return "d-meta";
  if (l.startsWith(" ")) return "d-ctx";
  return "d-plain";
}

function renderDiff(j) {
  if (j.empty) return '<p class="muted">' + CK_T("dev.diff_empty") + "</p>";
  const hl = window.HL;
  const esc2 = hl ? hl.esc : esc;
  const states = new Map();
  let file = "";
  let lang = "";
  const body = j.diff.split("\n").map((l) => {
    const cls = diffLineClass(l);
    if (l.startsWith("+++ ")) {
      const path = l.slice(4).trim();
      if (path !== "/dev/null") {
        file = path.replace(/^b\//, "");
        lang = hl && hl.langFromPath ? hl.langFromPath(file) : "";
        if (!states.has(file)) states.set(file, { block: "" });
      }
    }
    // hunk 只是檔案片段，可能從區塊註釋中間開始，也沒有結尾。
    // 若把狀態帶過 hunk，後面的程式碼會被誤染成註釋。
    if (cls === "d-hunk" && file) {
      states.set(file, { block: "" });
    }
    if (cls === "d-add" || cls === "d-del" || cls === "d-ctx") {
      const mark = l[0] || " ";
      // 每個檔案各自保存區塊註釋狀態；不要讓上一個檔案的註釋顏色溢出。
      const state = states.get(file) || { block: "" };
      const code = hl && hl.code ? hl.code(l.slice(1), state, lang) : esc2(l.slice(1));
      return `<span class="dline ${cls}"><span class="dmark">${esc2(mark)}</span>${code}</span>`;
    }
    return `<span class="dline ${cls}"><span class="dmark"> </span>${esc2(l)}</span>`;
  }).join("");
  return '<pre class="dpre">' + body + "</pre>" +
    (j.truncated ? '<p class="muted">' + CK_T("dev.diff_truncated") + "</p>" : "");
}

const diffCache = new Map();
async function loadDiff(box, params) {
  const qs = params.toString();
  if (diffCache.has(qs)) { box.innerHTML = diffCache.get(qs); box.hidden = false; return; }
  box.hidden = false;
  box.innerHTML = '<p class="muted">' + CK_T("dev.diff_loading") + "</p>";
  try {
    const res = await fetch("/development/diff?" + qs);
    const j = await res.json();
    if (!res.ok) throw Error(j.error || res.statusText);
    const html = renderDiff(j);
    diffCache.set(qs, html);
    box.innerHTML = html;
  } catch (e) {
    box.innerHTML = '<p class="empty">' + CK_T("dev.load_failed") + esc(e.message) + "</p>";
  }
}

/* 取目前 UI 語系的值：該語系 → en → 伺服器給的 fallback → 第一個值。 */
function localeText(map, fallback) {
  const loc = window.CK_getLocale ? window.CK_getLocale() : "";
  if (map && map[loc]) return map[loc];
  if (map && map.en) return map.en;
  if (fallback) return fallback;
  return map ? (Object.values(map)[0] || "") : "";
}

/* 文件群組標題（設定 title 優先，否則用 i18n 的預設分類名）。 */
function groupLabel(group) {
  return localeText(group.titles, group.title) ||
    (group.titleKey ? CK_T(group.titleKey) : CK_T("docs.unclassified"));
}

/* 「API 宣告」頁的篩選列；「文件」頁只顯示群組 chips。 */
function renderFilters() {
  const box = $("#filters");
  if (tab === "documents") {
    const docs = data.documents || [];
    const groups = data.docGroups || [];
    const counts = {};
    docs.forEach((doc) => { counts[doc.group] = (counts[doc.group] || 0) + 1; });
    if (docGroup && !groups.some((g) => g.id === docGroup)) docGroup = "";
    const chip = (value, label, color) =>
      `<button class="chip${value === docGroup ? " on" : ""}" data-docgroup="${esc(value)}">` +
      (color ? `<span class="dot color-${esc(color)}"></span>` : "") + esc(label) + "</button>";
    box.hidden = false;
    box.innerHTML = `<div class="chips">${chip("", CK_T("filter.all_groups"))}` +
      groups.filter((g) => counts[g.id]).map((g) =>
        chip(g.id, `${groupLabel(g)} (${counts[g.id]})`, g.color)).join("") +
      "</div>";
    return;
  }
  if (tab !== "symbols") { box.hidden = true; box.innerHTML = ""; return; }
  box.hidden = false;
  const symbols = data.symbols || [];
  const langs = [...new Set(symbols.map((s) => s.lang).filter(Boolean))];
  const kinds = [...new Set(symbols.map((s) => s.kind).filter(Boolean))].sort();
  const chip = (value, label) =>
    `<button class="chip${value === lang ? " on" : ""}" data-lang="${esc(value)}">${esc(label)}</button>`;
  const opt = (v, label) => `<option value="${esc(v)}"${v === group ? " selected" : ""}>${esc(label)}</option>`;
  box.innerHTML =
    `<div class="supported">${CK_T("filter.supported")}${esc((data.languages || []).join("、"))}</div>` +
    `<div class="frow"><div class="chips">${chip("", CK_T("filter.all_langs"))}${langs.map((l) => chip(l, l)).join("")}</div>` +
    `<label class="kindfilter">${CK_T("filter.kind")} <select id="kindsel"><option value="">${CK_T("filter.all")}</option>` +
    kinds.map((k) => `<option value="${esc(k)}"${k === kind ? " selected" : ""}>${esc(k)}</option>`).join("") +
    `</select></label>` +
    `<label class="groupfilter">${CK_T("filter.group")} <select id="groupsel">` +
    opt("file", CK_T("filter.by_file")) + opt("none", CK_T("filter.no_group")) +
    `</select></label></div>`;
}

/* 符號卡片：型別若有 members，收進可展開的「成員」區塊；成員卡片縮排呈現。 */
function symbolCard(r, nested) {
  const head = `<h2><a href="${esc(r.url)}">${esc(r.name)}</a></h2>` +
    `<div class="meta"><span class="kind">${esc(r.kind || kindOf(r.name))}</span>` +
    `${esc(r.repo)} · ${esc(r.file)}:${r.line}</div>` +
    (r.signature ? `<pre class="sig">${window.HL.block(r.signature)}</pre>` : "") +
    `<div class="doc rendered">${r.comment ? window.renderDoc(r.comment, window.markdownResolver(r.repo, r.file)) : '<p class="muted">' + CK_T("dev.no_comment") + '</p>'}</div>`;
  const members = r.members || [];
  const memberHtml = members.length
    ? `<details class="members"><summary>${CK_T("dev.members")} (${members.length})</summary>` +
      members.map((m) => symbolCard(m, true)).join("") + "</details>" : "";
  return `<article class="card${nested ? " member" : ""}">${head}${memberHtml}</article>`;
}

/* 文件分組標題：色點＋群組名＋（目前篩選後的）數量＋備註。 */
function docGroupHtml(r, count) {
  const title = localeText(r.groupTitles, r.groupTitle) ||
    (r.groupTitleKey ? CK_T(r.groupTitleKey) : CK_T("docs.unclassified"));
  const noteText = localeText(r.groupNotes, r.groupNote);
  const note = noteText ? `<span class="gnote">${mdInline(noteText)}</span>` : "";
  return `<h2 class="docgroup color-${esc(r.groupColor || "slate")}">` +
    `<span class="dot"></span><span class="gtitle">${esc(title)}</span>` +
    `<span class="count">(${count})</span>${note}</h2>`;
}

/* 文件分類設定的警告文字（重疊、未知群組、沒命中的 pattern 等）。 */
function warningText(w) {
  switch (w.type) {
    case "overlap": return CK_T("docs.warn_overlap", w.path, (w.groups || []).join("、"));
    case "unknown_group": return CK_T("docs.warn_unknown_group", w.group, w.path);
    case "bad_color": return CK_T("docs.warn_bad_color", w.color, w.group);
    case "duplicate_group": return CK_T("docs.warn_duplicate_group", w.group);
    case "group_without_id": return CK_T("docs.warn_group_without_id");
    case "bad_unlisted": return CK_T("docs.warn_bad_unlisted", w.value);
    case "unmatched_pattern": return CK_T("docs.warn_unmatched_pattern", w.group, w.pattern);
    case "unmatched_entry": return CK_T("docs.warn_unmatched_entry", w.path);
    default: return w.type;
  }
}

function docWarningsHtml(list) {
  return '<div class="docwarn"><strong>' + CK_T("docs.warn_title") + "</strong><ul>" +
    list.map((w) => "<li>" + esc(warningText(w)) + "</li>").join("") + "</ul></div>";
}

/* 單一資料列的 HTML（依分頁型別）。 */
function rowHtml(r) {
  if (tab === "features") {
    /* 通用渲染：保留鍵以外的所有欄位逐列列出；標籤可用該筆的 labels 對照，預設用 key。 */
    const reserved = new Set(["id", "name", "summary", "files", "docs", "labels"]);
    const labels = r.labels || {};
    const fields = Object.keys(r).filter((k) => !reserved.has(k))
      .map((k) => [labels[k] || k, Array.isArray(r[k]) ? r[k].join("、") : r[k]])
      .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
    return `<article class="card"><h2>${esc(r.name)}</h2><div class="meta">${esc(r.id)}</div>` +
      (r.summary ? `<p>${mdInline(r.summary, featureResolve())}</p>` : "") +
      (fields ? `<dl>${fields}</dl>` : "") +
      `<h3>${CK_T("dev.files")}</h3><div class="files">${links(r.files)}${links(r.docs)}</div></article>`;
  }
  if (tab === "symbols") return symbolCard(r);
  if (tab === "documents") {
    const text = r.text || "";
    const title = localeText(r.titles, r.title || r.name);
    const note = localeText(r.notes, r.note);
    return `<article class="card"><h2><a href="${esc(r.url)}">${esc(title)}</a></h2>` +
      `<div class="meta">${esc(r.name)}${r.repo ? " · " + esc(r.repo) : ""}</div>` +
      (note ? `<div class="docnote">${mdInline(note)}</div>` : "") +
      `<div class="preview">${esc(text.slice(0, 260))}${text.length > 260 ? " …" : ""}</div></article>`;
  }
  const list = (r.commits || []).map((c) => commitCard(r.name, c)).join("");
  return `<article class="card"><h2>${esc(r.name)}</h2><div class="meta">HEAD：${esc(r.head)}</div>` +
    `<h3>${CK_T("dev.uncommitted")}</h3><pre class="blob">${esc(r.changes || CK_T("dev.clean"))}</pre>` +
    `<div class="wt-wrap"><button class="wt-btn" type="button" data-repo="${esc(r.name)}">${CK_T("dev.worktree")}</button>` +
    `<div class="diff" hidden></div></div>` +
    `<h3>${CK_T("dev.commits20")}</h3><div class="commits">${list}</div>` +
    `<p class="muted">${CK_T("dev.recent_note", (data && data.recentCommits) || 20)}</p></article>`;
}

/* 「近期改動／版本」頁開頭的鎖定套件卡片。 */
function lockedHtml() {
  const deps = (data.lockedPackages || []).map((p) =>
    `<code>${esc(p.identity)}</code><code>${esc((p.revision || "").slice(0, 12))}</code>`).join("");
  return '<article class="card"><h2>' + CK_T("dev.locked") + '</h2><div class="deps">' + (deps || "<code>（無）</code><code></code>") + "</div>" +
    '<p class=muted>' + CK_T("dev.locked_note") + "</p></article>";
}

/* 量測頂部固定列的高度，寫入 CSS 變數（appbar 會換行，高度不固定，別寫死）。 */
function measureBars() {
  const s = document.documentElement.style;
  const appbar = document.querySelector(".appbar");
  const tabs = document.getElementById("tabs");
  const filters = document.getElementById("filters");
  if (appbar) s.setProperty("--appbar-h", appbar.offsetHeight + "px");
  if (tabs) s.setProperty("--tabs-h", tabs.offsetHeight + "px");
  if (filters && !filters.hidden) s.setProperty("--filters-h", filters.offsetHeight + "px");
}

function render() {
  if (!data) return;
  document.querySelectorAll("#tabs button").forEach((b) =>
    b.setAttribute("aria-pressed", b.dataset.key === tab));
  renderFilters();
  saveState();
  measureBars();
  const q = $("#search").value.toLowerCase();
  const repo = $("#repo").value;
  const match = (r) => JSON.stringify(r).toLowerCase().includes(q) &&
    (!repo || r.repo === repo || (r.id && tab === "features")) &&
    (tab !== "documents" || !docGroup || r.group === docGroup) &&
    (tab !== "symbols" || ((!lang || r.lang === lang) && (!kind || r.kind === kind || (r.members || []).some((m) => m.kind === kind))));

  rows = (data[tab] || []).filter(match);
  shown = 0;
  lastGroup = null;
  const box = $("#results");
  box.innerHTML = "";
  if (tab === "documents" && (data.docWarnings || []).length) {
    box.insertAdjacentHTML("beforeend", docWarningsHtml(data.docWarnings));
  }
  if (tab === "features" && data.featureError) {
    box.insertAdjacentHTML("beforeend",
      '<div class="docwarn"><strong>' + CK_T("dev.feature_error") + "</strong><p>" +
      esc(data.featureError) + "</p></div>");
  }
  if (!rows.length) {
    box.insertAdjacentHTML("beforeend", '<p class="empty">' + CK_T("dev.no_data") + "</p>");
    updateStatus(); return;
  }
  if (tab === "repos") box.insertAdjacentHTML("beforeend", lockedHtml());
  appendChunk();   /* 先渲染第一批，其餘捲到底再追加 */
}

/* 追加下一批（lazy）；symbols＋依檔案分組時，於檔案切換處插入 sticky 小標題。 */
function appendChunk() {
  const slice = rows.slice(shown, shown + CHUNK);
  let out = "";
  for (const r of slice) {
    if (tab === "symbols" && group === "file" && r.file !== lastGroup) {
      lastGroup = r.file;
      out += `<h3 class="group">${esc(r.file)}</h3>`;
    }
    if (tab === "documents" && r.group !== lastGroup) {
      lastGroup = r.group;
      const count = rows.filter((x) => x.group === r.group).length;
      out += docGroupHtml(r, count);
    }
    out += rowHtml(r);
  }
  if (out) $("#results").insertAdjacentHTML("beforeend", out);
  shown += slice.length;
  updateStatus();
}

/* 更新結果訊息與「回到頂端」鈕的可見度。 */
function updateStatus() {
  const suffix = tab === "symbols" ? CK_T("dev.filter_hint") : "";
  const more = shown < rows.length ? "　" + CK_T("dev.showing", shown, rows.length) : "";
  $("#message").textContent = CK_T("dev.result", rows.length) + suffix + more;
  const el = $("#totop");
  if (el) el.hidden = window.scrollY < 400;
}

window.addEventListener("scroll", () => {
  updateStatus();
  if (shown < rows.length &&
      window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 700) {
    appendChunk();
  }
});

async function load() {
  $("#message").textContent = CK_T("dev.loading");
  diffCache.clear();
  try {
    const response = await fetch("/development/data");
    const result = await response.json();
    if (!response.ok) throw Error(result.error);
    data = result;
    const repos = [...new Set((data.symbols.concat(data.documents)).map((r) => r.repo))].sort();
    const sel = $("#repo");
    sel.innerHTML = '<option value="">' + CK_T("dev.repo_all") + '</option>' +
      repos.map((r) => `<option value="${esc(r)}">${esc(r)}</option>`).join("");
    render();
  } catch (e) {
    $("#message").textContent = CK_T("dev.load_failed") + e.message;
  }
}

/* ── 初始化 ── */

loadState();
for (const [key, title] of Object.entries(LABELS)) {
  const b = document.createElement("button");
  b.textContent = CK_T(title); b.dataset.key = key;
  b.onclick = () => { tab = key; render(); };
  $("#tabs").append(b);
}
$("#search").oninput = render;
$("#repo").onchange = render;
$("#reload").onclick = load;

$("#filters").addEventListener("click", (e) => {
  const chip = e.target.closest(".chip");
  if (!chip) return;
  if (chip.dataset.docgroup !== undefined) docGroup = chip.dataset.docgroup;
  else lang = chip.dataset.lang;
  render();
});
$("#filters").addEventListener("change", (e) => {
  if (e.target.id === "kindsel") { kind = e.target.value; render(); }
  if (e.target.id === "groupsel") { group = e.target.value; render(); }
});

window.addEventListener("resize", measureBars);

/* 事件委派：提交標題、檔名、工作區差異鈕（#results 每次 render 會重建）。 */
$("#results").addEventListener("click", (e) => {
  const file = e.target.closest("a.cfile");
  if (file) {
    e.preventDefault();
    loadDiff(file.closest(".commit").querySelector(".diff"),
      new URLSearchParams({ repo: file.dataset.repo, hash: file.dataset.hash, path: file.dataset.path }));
    return;
  }
  const head = e.target.closest(".commit-head");
  if (head) {
    const box = head.parentElement.querySelector(".diff");
    if (!box.hidden && box.innerHTML) { box.hidden = true; return; }
    loadDiff(box, new URLSearchParams({ repo: head.parentElement.dataset.repo, hash: head.parentElement.dataset.hash }));
    return;
  }
  const wt = e.target.closest(".wt-btn");
  if (wt) loadDiff(wt.parentElement.querySelector(".diff"), new URLSearchParams({ repo: wt.dataset.repo, worktree: "1" }));
});

load();
