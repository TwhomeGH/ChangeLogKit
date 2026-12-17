"""changelogkit 單元測試：設定載入、歷史解析／寫入、開發索引路由、資產覆寫。

以暫存 git repo 為測試對象（不觸碰真實專案）。
"""

import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

_DEV_SPEC = importlib.util.spec_from_file_location(
    "ck_dev", Path(__file__).resolve().parents[1] / "tools" / "dev.py"
)
dev_tool = importlib.util.module_from_spec(_DEV_SPEC)
_DEV_SPEC.loader.exec_module(dev_tool)

from changelogkit import (  # noqa: E402
    apidocs,
    assets,
    backfill,
    capabilities,
    cli,
    community,
    config,
    docs,
    export,
    history,
    i18n,
    info,
    index,
    server,
    todo,
    workflows,
)

SAMPLE = """# 變更歷史

## 2026.01.02 10:00 第二筆

**類型**: 修正 · **檔案**: `a.swift`

### 問題 - 有問題
細節

---

## 2026.01.01 第一筆

**類型**: 功能

### 修改 - 新功能
- 細節

---
"""

SWIFT = """/// 一個測試型別。
public struct Thing {
    /// 執行。
    public func run() {}
}
"""

TOML = """[tool.changelog]
title = "測試專案"
history = "Docs/ChangeHistory.md"
"""


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


class TempRepo:
    """建立含 Git、變更歷史、Swift 與設定的暫存 repo。"""

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = self.root = Path(self._tmp.name)
        (root / "Docs").mkdir(parents=True)
        (root / "Docs" / "ChangeHistory.md").write_text(SAMPLE, encoding="utf-8")
        (root / "Sources").mkdir()
        (root / "Sources" / "Thing.swift").write_text(SWIFT, encoding="utf-8")
        (root / "Package.resolved").write_text(
            json.dumps({"pins": [{"identity": "x", "state": {"revision": "abc123"}}]}), encoding="utf-8"
        )
        (root / ".changelog.toml").write_text(TOML, encoding="utf-8")
        _git(root, "init", "-q")
        _git(root, "add", "-A")
        _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
        config.reset()
        config.load(root)
        return self

    def __exit__(self, *exc):
        config.reset()
        self._tmp.cleanup()


class CapabilitiesTests(unittest.TestCase):
    def test_snapshot_lists_recent_features(self):
        data = capabilities.snapshot()
        ids = {feature["id"] for feature in data["features"]}
        for expected in (
            "history.core",
            "api.docs",
            "serve.lan",
            "static.footer-local",
            "capabilities",
            "repo.info",
        ):
            self.assertIn(expected, ids)
        self.assertEqual(data["tool"], "changelogkit")
        self.assertEqual(data["schema"], 1)
        self.assertIn("capabilities", data["commands"])
        self.assertIn("info", data["commands"])

    def test_cli_capabilities_json(self):
        output = io.StringIO()
        with redirect_stdout(output):
            cli.main(["capabilities", "--json"])
        data = json.loads(output.getvalue())
        self.assertEqual(data["version"], capabilities.snapshot()["version"])
        self.assertTrue(any(feature["id"] == "static.export" for feature in data["features"]))


class InfoTests(unittest.TestCase):
    def test_snapshot_resolves_repo_paths(self):
        with TempRepo() as repo:
            data = info.snapshot()
            self.assertEqual(data["repoRoot"], str(repo.root))
            self.assertEqual(data["install"]["python"], sys.executable)
            self.assertTrue(data["install"]["module"])
            self.assertTrue(data["config"]["found"])
            self.assertEqual(data["history"]["path"], str(repo.root / "Docs" / "ChangeHistory.md"))
            self.assertTrue(data["history"]["exists"])
            self.assertFalse(data["features"]["exists"])
            self.assertEqual([source["name"] for source in data["sources"]], ["app"])
            self.assertTrue(data["sources"][0]["exists"])
            self.assertIn(str(assets.ASSETS), data["assets"]["default"])

    def test_no_config_uses_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = os.getcwd()
            os.chdir(directory)
            config.reset()
            try:
                data = info.snapshot()
            finally:
                os.chdir(previous)
                config.reset()
            self.assertFalse(data["config"]["found"])
            self.assertIsNone(data["config"]["path"])
            self.assertEqual(data["history"]["path"], str(Path(directory) / "Docs" / "ChangeHistory.md"))
            self.assertEqual(data["sources"][0]["name"], "app")

    def test_cli_info_json(self):
        with TempRepo():
            output = io.StringIO()
            with redirect_stdout(output):
                cli.main(["info", "--json"])
            data = json.loads(output.getvalue())
            self.assertEqual(data["schema"], 1)
            self.assertIn("repoRoot", data)
            self.assertTrue(data["config"]["found"])


class ServerTests(unittest.TestCase):
    def test_writable_defaults_to_loopback_only(self):
        self.assertTrue(server.writable_for("127.0.0.1"))
        self.assertTrue(server.writable_for("localhost"))
        self.assertFalse(server.writable_for("0.0.0.0"))
        self.assertFalse(server.writable_for("192.168.1.10"))

    def test_runtime_banner_includes_tool_and_python_versions(self):
        banner = server.runtime_banner()
        self.assertIn("changelogkit", banner)
        self.assertIn("Python", banner)
        self.assertIn("%d.%d.%d" % sys.version_info[:3], banner)
        self.assertIn(sys.executable, banner)

    def test_port_in_use_probe(self):
        import socket

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            port = sock.getsockname()[1]
            self.assertTrue(server._port_in_use(port))
        finally:
            sock.close()
        self.assertFalse(server._port_in_use(0))

    def test_writable_can_be_enabled_for_lan(self):
        self.assertTrue(server.writable_for("0.0.0.0", True))
        self.assertFalse(server.writable_for("127.0.0.1", False))


class ConfigTests(unittest.TestCase):
    def test_loads_table(self):
        with TempRepo() as repo:
            cfg = config.load()
            self.assertEqual(cfg.title, "測試專案")
            self.assertEqual(cfg.project, repo.root.name)
            self.assertEqual(cfg.root, repo.root.resolve())
            self.assertEqual(cfg.history, repo.root / "Docs/ChangeHistory.md")
            self.assertEqual(cfg.community, repo.root / "Docs/community.md")
            self.assertEqual([s.name for s in cfg.sources], ["app"])
            self.assertEqual(cfg.timezone, "local")

    def test_timezone_option(self):
        with TempRepo() as repo:
            (repo.root / ".changelog.toml").write_text(
                TOML + 'timezone = "Asia/Taipei"\n',
                encoding="utf-8",
            )
            config.reset()
            self.assertEqual(config.load(repo.root).timezone, "Asia/Taipei")

    def test_build_stamp_includes_utc_offset(self):
        previous = os.environ.get("SOURCE_DATE_EPOCH")
        os.environ["SOURCE_DATE_EPOCH"] = "0"
        try:
            self.assertEqual(export._build_stamp("UTC"), "1970-01-01 00:00 +00:00")
            self.assertEqual(export._build_stamp("+08:00"), "1970-01-01 08:00 +08:00")
        finally:
            if previous is None:
                del os.environ["SOURCE_DATE_EPOCH"]
            else:
                os.environ["SOURCE_DATE_EPOCH"] = previous

    def test_api_docs_config_and_order(self):
        with TempRepo() as repo:
            html = repo.root / "build" / "doxygen" / "html"
            html.mkdir(parents=True)
            (html / "index.html").write_text("<html>doxygen</html>", encoding="utf-8")
            (repo.root / ".changelog.toml").write_text(
                TOML
                + """
[[tool.changelog.api]]
id = "cpp"
title = "C++ API"
html = "build/doxygen/html"
order = 20

[[tool.changelog.api]]
id = "python"
title = "Python API"
url = "https://example.com/api/"
kind = "sphinx"
order = 10
""",
                encoding="utf-8",
            )
            config.reset()
            cfg = config.load(repo.root)
            self.assertEqual([doc.id for doc in cfg.api], ["python", "cpp"])
            cpp = cfg.api[1]
            self.assertEqual(cpp.html, html.resolve())
            self.assertEqual(cpp.mount, "cpp")
            self.assertFalse(cpp.embed)
            self.assertEqual(cfg.api_warnings, [])

    def test_api_docs_invalid_entries_are_warnings(self):
        with TempRepo() as repo:
            (repo.root / ".changelog.toml").write_text(
                TOML
                + """
[[tool.changelog.api]]
id = "missing"

[[tool.changelog.api]]
id = "dup"
url = "https://one.example/"

[[tool.changelog.api]]
id = "dup"
url = "https://two.example/"
""",
                encoding="utf-8",
            )
            config.reset()
            cfg = config.load(repo.root)
            self.assertEqual([doc.id for doc in cfg.api], ["dup"])
            self.assertGreaterEqual(len(cfg.api_warnings), 2)

    def test_api_nav_and_traversal(self):
        with TempRepo() as repo:
            html = repo.root / "build" / "api"
            html.mkdir(parents=True)
            (html / "index.html").write_text("<html>api</html>", encoding="utf-8")
            (repo.root / "secret.txt").write_text("secret", encoding="utf-8")
            doc = config.ApiDoc(
                id="cpp",
                title="C++ API",
                html=html,
                mount="cpp",
                embed=True,
            )
            nav = apidocs.nav_html([doc], "/")
            self.assertIn("/api-docs/cpp/", nav)
            self.assertIn("C++ API", nav)
            self.assertIn('target="_blank"', nav)
            self.assertIn('rel="noopener"', nav)
            self.assertIsNotNone(apidocs.resolve_asset(doc, "index.html"))
            self.assertIsNone(apidocs.resolve_asset(doc, "../secret.txt"))

            external = config.ApiDoc(id="swift", title="Swift API", url="https://swift.example/")
            external_nav = apidocs.nav_html([external])
            self.assertIn("https://swift.example/", external_nav)
            self.assertIn('target="_blank"', external_nav)

    def test_static_export_api_mount_and_external_link(self):
        with TempRepo() as repo:
            html = repo.root / "build" / "api"
            html.mkdir(parents=True)
            (html / "index.html").write_text("<html>api</html>", encoding="utf-8")
            (repo.root / ".changelog.toml").write_text(
                TOML
                + """
[[tool.changelog.api]]
id = "cpp"
title = "C++ API"
html = "build/api"
embed = true

[[tool.changelog.api]]
id = "py"
title = "Python API"
url = "https://python.example/api/"
""",
                encoding="utf-8",
            )
            config.reset()
            config.load(repo.root)
            out = repo.root / "site"
            export.export(out)
            self.assertTrue((out / "api-docs" / "cpp" / "index.html").is_file())
            dev = (out / "development" / "index.html").read_text(encoding="utf-8")
            self.assertIn("api-docs/cpp/", dev)
            self.assertIn("https://python.example/api/", dev)

    def test_static_export_rejects_api_output_inside_site(self):
        with TempRepo() as repo:
            (repo.root / "site" / "api").mkdir(parents=True)
            (repo.root / ".changelog.toml").write_text(
                TOML
                + """
[[tool.changelog.api]]
id = "cpp"
html = "site/api"
embed = true
""",
                encoding="utf-8",
            )
            config.reset()
            config.load(repo.root)
            with self.assertRaises(ValueError):
                export.export(repo.root / "site")

    def test_workflows_auto_and_disable(self):
        with TempRepo() as repo:
            workflow = repo.root / ".github" / "workflows" / "ci.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text("name: CI\n", encoding="utf-8")
            config.reset()
            self.assertEqual(config.load(repo.root).workflows, workflow.parent)

            (repo.root / ".changelog.toml").write_text(
                TOML + "[tool.changelog.workflows]\nenabled = false\n",
                encoding="utf-8",
            )
            config.reset()
            self.assertIsNone(config.load(repo.root).workflows)

    def test_todo_path(self):
        with TempRepo() as repo:
            self.assertIsNone(config.load().todo)

            (repo.root / "TODO.md").write_text("# TODO\n", encoding="utf-8")
            config.reset()
            self.assertEqual(config.load(repo.root).todo, repo.root / "TODO.md")

            (repo.root / "TODO.md").unlink()
            (repo.root / "Docs" / "TODO.md").write_text("# TODO\n", encoding="utf-8")
            config.reset()
            self.assertEqual(config.load(repo.root).todo, repo.root / "Docs" / "TODO.md")
            (repo.root / "Docs" / "TODO.md").unlink()

            (repo.root / "todo.md").write_text("# TODO\n", encoding="utf-8")
            (repo.root / ".changelog.toml").write_text(TOML + "\ntodo = false\n", encoding="utf-8")
            config.reset()
            self.assertIsNone(config.load(repo.root).todo)

            (repo.root / ".changelog.toml").write_text(TOML + '\ntodo = "TODO.md"\n', encoding="utf-8")
            config.reset()
            self.assertEqual(config.load(repo.root).todo, repo.root / "TODO.md")

    def test_project_override(self):
        with TempRepo() as repo:
            (repo.root / ".changelog.toml").write_text(TOML + '\nproject = "My App"\n', encoding="utf-8")
            config.reset()
            cfg = config.load(repo.root)
            self.assertEqual(cfg.project, "My App")

    def test_doc_group_accepts_single_path_string(self):
        groups = config._doc_groups([{"id": "x", "paths": "Docs/**"}])
        self.assertEqual(groups[0].paths, ("Docs/**",))

    def test_doc_group_accepts_localized_title(self):
        groups = config._doc_groups(
            [
                {
                    "id": "x",
                    "title": {"zh-TW": "開發", "en": "Dev"},
                    "note": {"en": "Notes"},
                }
            ]
        )
        self.assertEqual(groups[0].title["en"], "Dev")
        self.assertEqual(groups[0].note["en"], "Notes")

    def test_parses_docs_section(self):
        with TempRepo() as repo:
            (repo.root / ".changelog.toml").write_text(
                TOML + '\nrecent_commits = 5\n\n[tool.changelog.docs]\nunlisted = "folder"\nauto = false\n\n'
                '[[tool.changelog.docs.groups]]\nid = "dev"\ntitle = "開發者指南"\n'
                'color = "blue"\norder = 10\npaths = ["Docs/**"]\n\n'
                '[[tool.changelog.docs.entries]]\npath = "Docs/install.md"\nnote = "安裝"\n',
                encoding="utf-8",
            )
            config.reset()
            cfg = config.load(repo.root)
            self.assertEqual(cfg.docs_unlisted, "folder")
            self.assertFalse(cfg.docs_auto)
            self.assertEqual(cfg.recent_commits, 5)
            self.assertEqual(cfg.doc_groups[0].id, "dev")
            self.assertEqual(cfg.doc_groups[0].paths, ("Docs/**",))
            self.assertEqual(cfg.doc_entries[0].note, "安裝")


class WorkflowTests(unittest.TestCase):
    def test_scan_and_runtime_enrichment(self):
        with TempRepo() as repo:
            path = repo.root / ".github" / "workflows" / "ci.yml"
            path.parent.mkdir(parents=True)
            path.write_text(
                "jobs:\n"
                "  build:\n"
                "    steps:\n"
                "      - uses: actions/checkout@v5\n"
                "      - uses: owner/custom@v1\n"
                "      - uses: owner/repo/.github/workflows/reuse.yml@v1\n"
                "      - uses: docker://alpine:3\n"
                "      # uses: ignored/commented@v1\n",
                encoding="utf-8",
            )
            config.reset()
            cfg = config.load(repo.root)
            data = workflows.scan(cfg)
            self.assertEqual(len(data["actions"]), 4)
            self.assertEqual(data["actions"][0]["kind"], "action")
            self.assertEqual(data["actions"][2]["kind"], "workflow")
            self.assertEqual(data["actions"][3]["kind"], "docker")
            original = workflows._runtime
            original_latest = workflows._latest_release
            workflows._runtime = lambda repo, path, ref: ("node20", "")
            workflows._latest_release = lambda repo: ("v6.0.2", "")
            try:
                workflows.enrich(cfg, data)
            finally:
                workflows._runtime = original
                workflows._latest_release = original_latest
            self.assertEqual(data["actions"][0]["status"], "eol")
            self.assertEqual(data["actions"][0]["ref_kind"], "major")
            self.assertEqual(data["actions"][0]["latest"], "v6.0.2")
            self.assertEqual(data["actions"][0]["latest_status"], "major")
            self.assertIn("/releases", workflows._source_link(data["actions"][0]))
            self.assertEqual(workflows.classify("node24"), "ok")
            self.assertEqual(workflows.classify("node20"), "eol")

    def test_ref_kind_and_release_comparison(self):
        self.assertEqual(workflows._ref_kind("v6", "action"), "major")
        self.assertEqual(workflows._ref_kind("v6.0.1", "action"), "exact")
        self.assertEqual(workflows._ref_kind("0f8a1b3", "action"), "sha")
        self.assertEqual(workflows._ref_kind("main", "action"), "branch")
        self.assertEqual(workflows._compare_release("v6", "major", "v6.0.2"), "current")
        self.assertEqual(workflows._compare_release("v6", "major", "v7.0.0"), "major")
        self.assertEqual(workflows._compare_release("v6.0.1", "exact", "v6.0.2"), "patch")
        self.assertEqual(workflows._compare_release("v6.0.2", "exact", "v6.0.2"), "current")
        self.assertEqual(workflows._compare_release("0f8a1b3", "sha", "v7.0.0"), "pinned")

    def test_gh_json_decodes_utf8_output(self):
        original = workflows.subprocess.run
        captured = {}

        def fake_run(cmd, **kwargs):
            captured.update(kwargs)
            return types.SimpleNamespace(returncode=0, stdout='{"tag_name": "v1.0.0-測試"}')

        workflows.subprocess.run = fake_run
        try:
            data = workflows._gh_json("/repos/example/action/releases/latest")
        finally:
            workflows.subprocess.run = original
        self.assertEqual(data, {"tag_name": "v1.0.0-測試"})
        self.assertEqual(captured["encoding"], "utf-8")
        self.assertEqual(captured["errors"], "replace")

    def test_gh_json_handles_missing_stdout(self):
        original = workflows.subprocess.run

        def fake_run(cmd, **kwargs):
            return types.SimpleNamespace(returncode=0, stdout=None)

        workflows.subprocess.run = fake_run
        try:
            self.assertIsNone(workflows._gh_json("/repos/example/action/releases/latest"))
        finally:
            workflows.subprocess.run = original

    def test_local_action_expands_nested_uses(self):
        with TempRepo() as repo:
            workflow = repo.root / ".github" / "workflows" / "ci.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text(
                "jobs:\n  build:\n    steps:\n      - uses: ./.github/actions/setup\n",
                encoding="utf-8",
            )
            action = repo.root / ".github" / "actions" / "setup" / "action.yml"
            action.parent.mkdir(parents=True)
            action.write_text(
                "runs:\n  using: composite\n  steps:\n    - uses: actions/cache@v4\n",
                encoding="utf-8",
            )
            config.reset()
            cfg = config.load(repo.root)
            data = workflows.scan(cfg)
            self.assertEqual(len(data["actions"]), 2)
            self.assertEqual(data["actions"][0]["kind"], "local")
            self.assertTrue(data["actions"][0]["local_exists"])
            self.assertEqual(data["actions"][0]["runtime"], "composite")
            self.assertEqual(data["actions"][1]["workflow"], ".github/actions/setup/action.yml")
            self.assertEqual(data["actions"][1]["uses"], "actions/cache@v4")
            self.assertEqual(data["actions"][1]["kind"], "action")

    def test_local_reusable_workflow_is_not_expanded_as_action(self):
        with TempRepo() as repo:
            workflow = repo.root / ".github" / "workflows" / "main.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text(
                "jobs:\n  build:\n    uses: ./.github/workflows/unit-tests.yml\n",
                encoding="utf-8",
            )
            (repo.root / ".github" / "workflows" / "unit-tests.yml").write_text(
                "jobs:\n  test:\n    steps:\n      - uses: actions/checkout@v5\n",
                encoding="utf-8",
            )
            config.reset()
            cfg = config.load(repo.root)
            data = workflows.scan(cfg)
            self.assertEqual(len(data["actions"]), 2)
            self.assertEqual(data["actions"][0]["kind"], "workflow")
            self.assertEqual(data["actions"][0]["uses"], "./.github/workflows/unit-tests.yml")

    def test_missing_local_action_is_reported(self):
        with TempRepo() as repo:
            workflow = repo.root / ".github" / "workflows" / "ci.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text(
                "jobs:\n  build:\n    steps:\n      - uses: ./.github/actions/missing\n",
                encoding="utf-8",
            )
            config.reset()
            cfg = config.load(repo.root)
            data = workflows.scan(cfg)
            self.assertEqual(data["actions"][0]["local_error"], "missing")
            self.assertTrue(any("本地 action 不存在" in warning for warning in data["warnings"]))

    def test_workflow_digest_tracks_local_files(self):
        with TempRepo() as repo:
            workflow = repo.root / ".github" / "workflows" / "ci.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text(
                "jobs:\n  build:\n    steps:\n      - uses: actions/checkout@v5\n", encoding="utf-8"
            )
            config.reset()
            cfg = config.load(repo.root)
            first = workflows.digest(cfg)
            workflow.write_text(
                "jobs:\n  build:\n    steps:\n      - uses: actions/cache@v4\n", encoding="utf-8"
            )
            self.assertNotEqual(first, workflows.digest(cfg))

    def test_report_cache_reuses_unchanged_scan(self):
        with TempRepo() as repo:
            workflow = repo.root / ".github" / "workflows" / "ci.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text(
                "jobs:\n  build:\n    steps:\n      - uses: actions/checkout@v5\n", encoding="utf-8"
            )
            config.reset()
            cfg = config.load(repo.root)
            workflows.clear_cache()
            calls = []
            original_runtime = workflows._runtime
            original_latest = workflows._latest_release
            workflows._runtime = lambda repo, path, ref: calls.append("runtime") or ("node24", "")
            workflows._latest_release = lambda repo: calls.append("latest") or ("v6.0.2", "")
            try:
                workflows.report(cfg)
                workflows.report(cfg)
            finally:
                workflows._runtime = original_runtime
                workflows._latest_release = original_latest
            self.assertEqual(calls, ["runtime", "latest"])

    def test_workflows_cli_json(self):
        with TempRepo() as repo:
            workflow = repo.root / ".github" / "workflows" / "ci.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text(
                "jobs:\n  build:\n    steps:\n      - uses: actions/checkout@v5\n", encoding="utf-8"
            )
            (repo.root / ".changelog.toml").write_text(
                TOML + "[tool.changelog.workflows]\nruntime = false\nlatest = false\n",
                encoding="utf-8",
            )
            config.reset()
            config.load(repo.root)
            output = io.StringIO()
            with redirect_stdout(output):
                cli.main(["workflows", "--json"])
            data = json.loads(output.getvalue())
            self.assertEqual(data["actions"][0]["uses"], "actions/checkout@v5")
            self.assertEqual(data["actions"][0]["status"], "unknown")

    def test_workflows_page_and_export(self):
        with TempRepo() as repo:
            workflow = repo.root / ".github" / "workflows" / "ci.yml"
            workflow.parent.mkdir(parents=True)
            workflow.write_text(
                "jobs:\n  build:\n    steps:\n      - uses: actions/checkout@v5\n", encoding="utf-8"
            )
            (repo.root / ".changelog.toml").write_text(
                TOML + "[tool.changelog.workflows]\nruntime = false\nlatest = false\n",
                encoding="utf-8",
            )
            config.reset()
            config.load(repo.root)
            page = index.workflows_page()
            self.assertIn("actions/checkout@v5", page)
            out = repo.root / "_site"
            export.export(out)
            self.assertTrue((out / "development" / "workflows.html").is_file())
            dev = (out / "development" / "index.html").read_text(encoding="utf-8")
            self.assertIn("development/workflows.html", dev)


class DevToolTests(unittest.TestCase):
    def test_build_env_prepends_source(self):
        env = dev_tool.build_env({"PYTHONPATH": "existing"})
        self.assertTrue(env["PYTHONPATH"].startswith(str(dev_tool.SOURCE) + os.pathsep))
        self.assertTrue(env["PYTHONPATH"].endswith("existing"))

    def test_help_and_forwarded_help(self):
        script = Path(__file__).resolve().parents[1] / "tools" / "dev.py"
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        run = subprocess.run(
            [sys.executable, str(script), "--help"], capture_output=True, text=True, encoding="utf-8", env=env
        )
        self.assertEqual(run.returncode, 0)
        self.assertIn("--repo", run.stdout)
        self.assertIn("serve --help", run.stdout)
        run = subprocess.run(
            [sys.executable, str(script), "--dry-run", "--", "serve", "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
        )
        self.assertEqual(run.returncode, 0)
        self.assertIn("-m changelogkit serve --help", run.stderr)

    def test_find_config_walks_up(self):
        with TempRepo() as repo:
            nested = repo.root / "Docs" / "development"
            nested.mkdir()
            self.assertEqual(dev_tool.find_config(nested), repo.root / ".changelog.toml")


class TodoTests(unittest.TestCase):
    def test_parse_and_render(self):
        text = "# T\n\n## A\n- [ ] one\n  - [x] two\n```\n- [ ] ignored\n```\n## B\n- [X] three\n"
        data = todo.parse_text(text)
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["done"], 2)
        self.assertEqual(data["open"], 1)
        self.assertEqual([section["title"] for section in data["sections"]], ["A", "B"])
        out = todo.render(data)
        self.assertIn("todo-item done", out)
        self.assertIn("(1/1)", out)
        self.assertIn('id="todo-sec-0"', out)
        self.assertNotIn("ignored", out)

    def test_missing_file_is_empty(self):
        data = todo.parse("does-not-exist.md")
        self.assertEqual(data["total"], 0)
        self.assertEqual(todo.render(data), "")


class VersionCheckTests(unittest.TestCase):
    def test_version_and_tag(self):
        root = Path(__file__).resolve().parents[1]
        script = root / "tools" / "check_version.py"
        pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
        version = re.search(r'^version = "([^"]+)"', pyproject, re.M).group(1)
        env = dict(os.environ, PYTHONIOENCODING="utf-8")

        def run(*args):
            return subprocess.run(
                [sys.executable, str(script), *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=env,
            )

        self.assertEqual(run().returncode, 0)
        self.assertEqual(run("--tag", "v" + version).returncode, 0)
        bad = run("--tag", "v0.0.0")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("ERROR", bad.stderr)


class DocsTests(unittest.TestCase):
    @staticmethod
    def cfg(groups=(), entries=(), unlisted="other", auto=True):
        return config.Config(
            root=Path("."),
            title="t",
            history=Path("h"),
            features=None,
            community=None,
            assets=None,
            doc_groups=list(groups),
            doc_entries=list(entries),
            docs_unlisted=unlisted,
            docs_auto=auto,
        )

    def test_groups_and_entry_override(self):
        cfg = self.cfg(
            groups=[
                config.DocGroup(
                    "dev", "開發者指南", "blue", "說明", 10, ("Docs/development/**", "Docs/api/**")
                )
            ],
            entries=[config.DocEntry("Docs/api/README.md", "API 總覽", "先看這份")],
        )
        result, groups, warnings = docs.resolve(
            [
                {"name": "Docs/api/README.md", "repo": "app", "url": "u", "text": "x"},
                {"name": "Docs/development/testing.md", "repo": "app", "url": "u", "text": "x"},
                {"name": "Docs/misc.md", "repo": "app", "url": "u", "text": "x"},
            ],
            cfg,
        )
        self.assertEqual([d["group"] for d in result], ["dev", "dev", "other"])
        self.assertEqual(result[0]["title"], "API 總覽")
        self.assertEqual(result[0]["note"], "先看這份")
        self.assertEqual(result[1]["title"], "testing")
        self.assertEqual(groups[-1]["id"], "other")
        self.assertEqual(warnings, [])

    def test_overlap_is_warning_not_guess(self):
        cfg = self.cfg(
            groups=[
                config.DocGroup("a", "A", "blue", "", 10, ("Docs/**",)),
                config.DocGroup("b", "B", "green", "", 20, ("Docs/api/**",)),
            ]
        )
        result, _, warnings = docs.resolve([{"name": "Docs/api/x.md"}], cfg)
        self.assertEqual(result[0]["group"], "other")
        self.assertTrue(any(w["type"] == "overlap" for w in warnings))

    def test_bad_color_falls_back(self):
        cfg = self.cfg(groups=[config.DocGroup("a", "A", "pink", "", 10, ("Docs/**",))])
        result, _, warnings = docs.resolve([{"name": "Docs/x.md"}], cfg)
        self.assertEqual(result[0]["groupColor"], "slate")
        self.assertTrue(any(w["type"] == "bad_color" for w in warnings))

    def test_color_aliases(self):
        cfg = self.cfg(
            groups=[
                config.DocGroup("a", "A", "orange", "", 10, ("Docs/api/**",)),
                config.DocGroup("b", "B", "gray", "", 20, ("Docs/other/**",)),
            ]
        )
        result, groups, warnings = docs.resolve([{"name": "Docs/api/x.md"}], cfg)
        self.assertEqual(result[0]["groupColor"], "amber")
        self.assertEqual([group["color"] for group in groups], ["amber", "slate"])
        self.assertFalse(any(w["type"] == "bad_color" for w in warnings))

    def test_hidden_unlisted(self):
        result, _, _ = docs.resolve([{"name": "Docs/x.md"}], self.cfg(unlisted="hidden"))
        self.assertEqual(result, [])

    def test_folder_unlisted(self):
        result, _, _ = docs.resolve(
            [{"name": "Docs/api/x.md"}, {"name": "Docs/ops/y.md"}], self.cfg(unlisted="folder", auto=False)
        )
        self.assertEqual([d["group"] for d in result], ["folder:api", "folder:ops"])

    def test_auto_fallback_groups(self):
        result, groups, warnings = docs.resolve(
            [
                {"name": "Docs/api/README.md"},
                {"name": "Docs/development/guide.md"},
                {"name": "Docs/guide/start.md"},
                {"name": "Docs/deploy/run.md"},
                {"name": "Docs/design/adr.md"},
                {"name": "Docs/misc.md"},
            ],
            self.cfg(),
        )
        self.assertEqual(
            [d["group"] for d in result],
            ["auto:dev", "auto:dev", "auto:guide", "auto:ops", "auto:design", "other"],
        )
        self.assertEqual(result[0]["groupTitleKey"], "docs.auto.dev")
        self.assertEqual(warnings, [])

    def test_config_overrides_auto(self):
        cfg = self.cfg(groups=[config.DocGroup("custom", "自訂", "violet", "", 5, ("Docs/api/**",))])
        result, _, _ = docs.resolve([{"name": "Docs/api/x.md"}, {"name": "Docs/development/y.md"}], cfg)
        self.assertEqual([d["group"] for d in result], ["custom", "auto:dev"])

    def test_auto_disabled(self):
        result, _, _ = docs.resolve([{"name": "Docs/api/x.md"}], self.cfg(auto=False))
        self.assertEqual(result[0]["group"], "other")

    def test_auto_uses_deepest_folder(self):
        result, _, _ = docs.resolve([{"name": "Docs/guide/design/x.md"}], self.cfg())
        self.assertEqual(result[0]["group"], "auto:design")

    def test_localized_group_and_entry(self):
        previous = i18n.current()
        try:
            i18n.set_language("en")
            cfg = self.cfg(
                groups=[
                    config.DocGroup(
                        "dev",
                        {"zh-TW": "開發者指南", "en": "Developer guide"},
                        "blue",
                        {"zh-TW": "說明", "en": "Notes"},
                        10,
                        ("Docs/api/**",),
                    )
                ],
                entries=[
                    config.DocEntry(
                        "Docs/api/README.md",
                        {"zh-TW": "API 總覽", "en": "API overview"},
                        {"zh-TW": "先看這份", "en": "Start here"},
                    )
                ],
            )
            result, _, _ = docs.resolve([{"name": "Docs/api/README.md"}], cfg)
            self.assertEqual(result[0]["title"], "API overview")
            self.assertEqual(result[0]["note"], "Start here")
            self.assertEqual(result[0]["titles"]["zh-TW"], "API 總覽")
            self.assertEqual(result[0]["groupTitle"], "Developer guide")
            self.assertEqual(result[0]["groupTitles"]["zh-TW"], "開發者指南")
            self.assertEqual(result[0]["groupNote"], "Notes")
        finally:
            i18n.set_language(previous)

    def test_unmatched_pattern_warning(self):
        cfg = self.cfg(groups=[config.DocGroup("a", "A", "blue", "", 10, ("Docs/none/**",))])
        _, _, warnings = docs.resolve([{"name": "Docs/x.md"}], cfg)
        self.assertTrue(any(w["type"] == "unmatched_pattern" for w in warnings))

    def test_all_patterns_count_as_used(self):
        cfg = self.cfg(groups=[config.DocGroup("a", "A", "blue", "", 10, ("Docs/**", "Docs/api/**"))])
        _, _, warnings = docs.resolve([{"name": "Docs/api/x.md"}], cfg)
        self.assertFalse(any(w["type"] == "unmatched_pattern" for w in warnings))

    def test_suggestion_builds_folder_patterns(self):
        groups = docs.suggestion(
            [
                {"name": "Docs/api/x.md"},
                {"name": "Docs/development/y.md"},
                {"name": "Docs/guide/z.md"},
                {"name": "Docs/random.md"},
            ]
        )
        by_id = {group["id"]: group for group in groups}
        self.assertEqual(by_id["dev"]["patterns"], ["Docs/api/**", "Docs/development/**"])
        self.assertEqual(by_id["guide"]["patterns"], ["Docs/guide/**"])
        self.assertNotIn("other", by_id)

    def test_docs_cli_check_and_init(self):
        with TempRepo() as repo:
            (repo.root / "Docs" / "api").mkdir()
            (repo.root / "Docs" / "api" / "README.md").write_text("# API\n", encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.cmd_docs(types.SimpleNamespace(summary=False))
            self.assertEqual(code, 0)
            self.assertIn("Docs/api/README.md", out.getvalue())
            self.assertIn("[auto:dev]", out.getvalue())

            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                cli.cmd_docs_init(types.SimpleNamespace())
            toml = out.getvalue()
            self.assertIn("[tool.changelog.docs]", toml)
            self.assertIn('id = "dev"', toml)
            self.assertIn('"Docs/api/**"', toml)

    def test_docs_cli_returns_error_on_overlap(self):
        with TempRepo() as repo:
            (repo.root / ".changelog.toml").write_text(
                TOML + '\n[[tool.changelog.docs.groups]]\nid = "a"\npaths = ["Docs/**"]\n\n'
                '[[tool.changelog.docs.groups]]\nid = "b"\npaths = ["Docs/api/**"]\n',
                encoding="utf-8",
            )
            (repo.root / "Docs" / "api").mkdir()
            (repo.root / "Docs" / "api" / "x.md").write_text("# X\n", encoding="utf-8")
            config.reset()
            config.load(repo.root)
            out = io.StringIO()
            with redirect_stdout(out):
                code = cli.cmd_docs(types.SimpleNamespace(summary=True))
            self.assertEqual(code, 1)
            self.assertIn("ERROR", out.getvalue())

    def test_snapshot_classifies_documents(self):
        with TempRepo() as repo:
            api = repo.root / "Docs" / "api"
            api.mkdir()
            (api / "README.md").write_text("# API\n", encoding="utf-8")
            (repo.root / ".changelog.toml").write_text(
                TOML + '\n[[tool.changelog.docs.groups]]\nid = "dev"\ntitle = "開發者指南"\n'
                'color = "blue"\npaths = ["Docs/api/**"]\n',
                encoding="utf-8",
            )
            config.reset()
            config.load(repo.root)
            data = index.snapshot()
            doc = next(d for d in data["documents"] if d["name"] == "Docs/api/README.md")
            self.assertEqual(doc["group"], "dev")
            self.assertEqual(doc["groupTitle"], "開發者指南")
            self.assertTrue(any(g["id"] == "dev" for g in data["docGroups"]))


class ExportTests(unittest.TestCase):
    def test_diff_html_marks_file_for_language_aware_highlighting(self):
        html = export._diff_html(
            "diff --git a/src/x.mjs b/src/x.mjs\n"
            "--- a/src/x.mjs\n"
            "+++ b/src/x.mjs\n"
            "@@ -1 +1 @@\n"
            "+const x = 1;\n"
        )
        self.assertIn('data-file="src/x.mjs"', html)
        self.assertIn('data-line="+const x = 1;"', html)

    def test_doc_url_is_stable_and_encoded(self):
        self.assertEqual(export._doc_url("app", "Docs/api/README.md"), "docs/app/Docs/api/README.html")
        self.assertEqual(export._doc_url("app", "Docs/my doc.md"), "docs/app/Docs/my%20doc.html")
        self.assertNotEqual(export._doc_url("app", "Docs/x.md"), export._doc_url("lib", "Docs/x.md"))

    def test_static_footer_has_time_markup(self):
        with TempRepo() as repo:
            config.reset()
            config.load(repo.root)
            out = repo.root / "_site"
            export.export(out)
            page = (out / "index.html").read_text(encoding="utf-8")
            self.assertRegex(
                page,
                r'<time datetime="\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z" data-ck-time>',
            )

    def test_static_footer_respects_fixed_timezone(self):
        with TempRepo() as repo:
            (repo.root / ".changelog.toml").write_text(TOML + 'timezone = "UTC"\n', encoding="utf-8")
            config.reset()
            config.load(repo.root)
            out = repo.root / "_site"
            export.export(out)
            page = (out / "index.html").read_text(encoding="utf-8")
            self.assertRegex(page, r'data-ck-time-fixed="1"')

    def test_static_todo_page(self):
        with TempRepo() as repo:
            (repo.root / "TODO.md").write_text(
                "# TODO\n\n## A\n- [ ] 見 [文件](./Docs/a.md)\n- [x] two\n", encoding="utf-8"
            )
            config.reset()
            config.load(repo.root)
            out = repo.root / "_site"
            export.export(out)

            page = (out / "development" / "todo.html").read_text(encoding="utf-8")
            self.assertIn("(1/2)", page)
            self.assertIn("todo-item done", page)
            self.assertIn('id="todo-index"', page)
            self.assertIn('id="todo-sec-0"', page)
            self.assertIn("../development/todo.html", page)
            self.assertIn("../docs/app/TODO.html", page)
            self.assertIn("CK_TODO_PATH", page)
            self.assertIn("markdownStaticResolver", page)
            self.assertIn("[文件](./Docs/a.md)", page)
            self.assertTrue((out / "docs" / "app" / "TODO.html").is_file())
            dev = (out / "development" / "index.html").read_text(encoding="utf-8")
            self.assertIn("../development/todo.html", dev)

    def test_empty_todo_shows_link_and_hint(self):
        with TempRepo() as repo:
            (repo.root / "TODO.md").write_text("# TODO\n\n- plain note\n", encoding="utf-8")
            config.reset()
            config.load(repo.root)
            self.assertIn("/todo", index.todo_link())
            out = repo.root / "_site"
            export.export(out)
            page = (out / "development" / "todo.html").read_text(encoding="utf-8")
            self.assertIn('id="todo-hint"', page)
            dev = (out / "development" / "index.html").read_text(encoding="utf-8")
            self.assertIn("../development/todo.html", dev)

    def test_static_pages_use_stable_urls_and_split_repos(self):
        with TempRepo() as repo:
            api = repo.root / "Docs" / "api"
            api.mkdir()
            (api / "README.md").write_text("# API\n", encoding="utf-8")
            out = repo.root / "_site"
            export.export(out)

            self.assertTrue((out / "docs" / "app" / "Docs" / "api" / "README.html").is_file())
            self.assertFalse((out / "docs" / "0.html").exists())

            dev = (out / "development" / "index.html").read_text(encoding="utf-8")
            self.assertIn("../docs/app/Docs/api/README.html", dev)
            self.assertIn("<title>%s · " % repo.root.name, dev)
            self.assertNotIn('class="commit"', dev)
            self.assertNotIn('class="sig"', dev)

            symbols_page = (out / "development" / "symbols.html").read_text(encoding="utf-8")
            self.assertIn('class="sig"', symbols_page)
            self.assertIn('class="symgroup"', symbols_page)
            self.assertIn('id="expandall"', symbols_page)

            repos = (out / "development" / "repos.html").read_text(encoding="utf-8")
            self.assertIn('class="commit-row"', repos)
            self.assertIn("init", repos)
            match = re.search(r'href="commits/app/([^"]+)"', repos)
            self.assertIsNotNone(match)
            commit_page = out / "development" / "commits" / "app" / match.group(1)
            self.assertTrue(commit_page.is_file())
            commit_html = commit_page.read_text(encoding="utf-8")
            self.assertIn('class="dline', commit_html)
            self.assertIn('data-file="', commit_html)
            self.assertIn("init", commit_html)

            doc = (out / "docs" / "app" / "Docs" / "api" / "README.html").read_text(encoding="utf-8")
            self.assertIn("../../../../assets/theme.css", doc)
            self.assertIn("../../../../development/", doc)
            self.assertIn('class="docbadge color-blue"', doc)
            self.assertIn("doc-group-auto-dev", doc)
            self.assertIn('id="doctoc"', doc)
            self.assertIn("app:Docs/api/README.md", doc)


class MultiSourceExportTests(unittest.TestCase):
    def test_same_doc_name_gets_source_specific_pages(self):
        with TempRepo() as repo:
            for name in ("a", "b"):
                (repo.root / name / "Docs").mkdir(parents=True)
                (repo.root / name / "Docs" / "x.md").write_text("# %s\n" % name, encoding="utf-8")
            (repo.root / "a" / "Docs" / "ChangeHistory.md").write_text("# History\n", encoding="utf-8")
            (repo.root / ".changelog.toml").write_text(
                '[tool.changelog]\ntitle = "multi"\nhistory = "a/Docs/ChangeHistory.md"\n\n'
                '[[tool.changelog.sources]]\nname = "app"\npath = "a"\n\n'
                '[[tool.changelog.sources]]\nname = "lib"\npath = "b"\n',
                encoding="utf-8",
            )
            config.reset()
            config.load(repo.root)
            out = repo.root / "_site"
            export.export(out)

            self.assertTrue((out / "docs" / "app" / "Docs" / "x.html").is_file())
            self.assertTrue((out / "docs" / "lib" / "Docs" / "x.html").is_file())
            dev = (out / "development" / "index.html").read_text(encoding="utf-8")
            self.assertIn("../docs/app/Docs/x.html", dev)
            self.assertIn("../docs/lib/Docs/x.html", dev)
            app = (out / "docs" / "app" / "Docs" / "x.html").read_text(encoding="utf-8")
            lib = (out / "docs" / "lib" / "Docs" / "x.html").read_text(encoding="utf-8")
            self.assertIn('CK_DOC_REPO = "app"', app)
            self.assertIn('CK_DOC_REPO = "lib"', lib)
            self.assertIn("app:Docs/x.md", app)
            self.assertIn("lib:Docs/x.md", lib)


class HistoryTests(unittest.TestCase):
    def test_parse(self):
        with TempRepo():
            entries = history.parse_entries()
            self.assertEqual([e["title"] for e in entries], ["第二筆", "第一筆"])
            self.assertEqual(entries[0]["date"], "2026.01.02")
            self.assertEqual(entries[0]["time"], "10:00")

    def test_insert_prepends(self):
        with TempRepo():
            history.insert_block(history.build_block("2026.02.01", "新紀錄", "功能", "b.swift"))
            self.assertEqual(history.parse_entries()[0]["title"], "新紀錄")

    def test_insert_block_with_body_subheading_stays_one_entry(self):
        with TempRepo():
            history.insert_block(
                history.build_block(
                    "2026.02.03",
                    "單筆紀錄",
                    "修復",
                    "",
                    change_detail="## 結束直播\n- 內容",
                )
            )
            titles = [entry["title"] for entry in history.parse_entries()]
            self.assertEqual(titles[0], "單筆紀錄")
            self.assertNotIn("結束直播", titles)

    def test_sort_lines_orders_by_time(self):
        lines = [
            "# History",
            "",
            "## 2026.11.08 05:28 A",
            "",
            "## 2026.11.08 16:50 B",
            "",
            "## 2026.11.06 12:00 C",
            "",
            "## 2026.11.08 14:22 D",
            "",
        ]
        ordered = backfill.sort_lines(lines)
        headings = [line for line in ordered if line.startswith("## ")]
        self.assertEqual(
            headings,
            [
                "## 2026.11.08 16:50 B",
                "## 2026.11.08 14:22 D",
                "## 2026.11.08 05:28 A",
                "## 2026.11.06 12:00 C",
            ],
        )

    def test_sort_ignores_commented_and_fenced_headings(self):
        lines = [
            "# History",
            "",
            "## 2026.11.08 05:00 A",
            "A",
            "<!--",
            "## YYYY.MM.DD HH:MM example",
            "-->",
            "```md",
            "## not a heading",
            "```",
            "## 2026.11.08 16:00 B",
            "B",
        ]
        ordered = backfill.sort_lines(lines)
        heads = [ordered[i] for i in backfill._entry_heads(ordered)]
        self.assertEqual(heads, ["## 2026.11.08 16:00 B", "## 2026.11.08 05:00 A"])
        self.assertIn("## YYYY.MM.DD HH:MM example", ordered)
        self.assertIn("## not a heading", ordered)

    def test_backfill_sort_apply_writes_order(self):
        with TempRepo() as repo:
            path = repo.root / "Docs" / "ChangeHistory.md"
            path.write_text(
                "# History\n\n## 2026.11.08 05:28 A\n\nA\n\n---\n\n## 2026.11.08 16:50 B\n\nB\n\n---\n",
                encoding="utf-8",
            )
            backfill.backfill(apply=True, sort=True)
            headings = [
                line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("## ")
            ]
            self.assertEqual(headings, ["## 2026.11.08 16:50 B", "## 2026.11.08 05:28 A"])

    def test_sort_cli(self):
        with TempRepo() as repo:
            path = repo.root / "Docs" / "ChangeHistory.md"
            path.write_text(
                "# History\n\n## 2026.11.08 05:28 A\n\nA\n\n---\n\n## 2026.11.08 16:50 B\n\nB\n\n---\n",
                encoding="utf-8",
            )
            cli.main(["sort", "--apply"])
            headings = [
                line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("## ")
            ]
            self.assertEqual(headings, ["## 2026.11.08 16:50 B", "## 2026.11.08 05:28 A"])

    def test_build_block_change_detail(self):
        block = history.build_block(
            "2026.02.01",
            "細節測試",
            "修復",
            "a.swift",
            changes=["摘要", "其他項目"],
            change_detail="細節一\n細節二",
        )
        self.assertIn("### 修改 - 摘要", block)
        self.assertIn("細節一\n細節二", block)
        self.assertIn("- 其他項目", block)
        self.assertLess(block.index("細節一"), block.index("- 其他項目"))

    def test_build_block_demotes_body_headings(self):
        block = history.build_block(
            "2026.02.02",
            "內文標題",
            "修復",
            "",
            problem="問題摘要\n## 問題細節\n內容",
            change_detail="# 大標\n## 中標\n- 項目",
        )
        self.assertIn("### 問題細節\n\n內容", block)
        self.assertIn("### 大標\n\n### 中標\n\n- 項目", block)
        self.assertEqual(sum(1 for line in block.splitlines() if line.startswith("## ")), 1)
        entries = history.parse_entries(block)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "內文標題")

    def test_parse_entries_ignores_body_subheadings(self):
        text = "# H\n\n## 2026.01.01 10:00 主紀錄\n\n## 結束直播\n\n- 內容\n\n## 2026.01.02 10:00 下一筆\n"
        entries = history.parse_entries(text)
        self.assertEqual([e["title"] for e in entries], ["主紀錄", "下一筆"])
        self.assertIn("## 結束直播", entries[0]["raw"])

    def test_parse_entries_keeps_undated_legacy_file(self):
        text = "# H\n\n## 沒有日期的條目\n\n內容\n"
        entries = history.parse_entries(text)
        self.assertEqual(len(entries), 1)
        self.assertIsNone(entries[0]["date"])

    def test_build_block_strips_md026_punctuation(self):
        block = history.build_block(
            "2026.06.01",
            "標題句號。",
            "修復",
            "a.swift",
            problem="症狀摘要。\n細節句。",
            root_cause="根因摘要！",
            changes=["核心改動？", "其他改動。"],
        )
        self.assertIn("## 2026.06.01 標題句號\n", block)
        self.assertIn("### 問題 - 症狀摘要\n", block)
        self.assertIn("細節句。", block)  # 內文標點保留
        self.assertIn("### 根因 - 根因摘要\n", block)
        self.assertIn("### 修改 - 核心改動\n", block)
        self.assertIn("- 其他改動。", block)  # 條列標點保留
        for line in block.splitlines():
            if line.startswith("#"):
                self.assertNotRegex(line, r"[.,;:!?。，；：！？]$")

    def test_heading_text_keeps_non_md026_marks(self):
        # MD026 不涵蓋省略號與破折號，不應誤刪。
        block = history.build_block("2026.06.02", "等等…", "功能", "", problem="真的嗎—")
        self.assertIn("## 2026.06.02 等等…", block)
        self.assertIn("### 問題 - 真的嗎—", block)

    def test_add_cli_strips_heading_punctuation(self):
        with TempRepo():
            cli.main(
                [
                    "add",
                    "CLI 句號。",
                    "--problem",
                    "症狀。",
                    "--cause",
                    "根因；",
                    "--change",
                    "改動:",
                    "--change",
                    "其他。",
                ]
            )
            raw = history.parse_entries()[0]["raw"]
            self.assertIn("### 問題 - 症狀\n", raw)
            self.assertIn("### 根因 - 根因\n", raw)
            self.assertIn("### 修改 - 改動\n", raw)
            self.assertIn("- 其他。", raw)

    def test_add_cli_body(self):
        with TempRepo():
            cli.main(
                [
                    "add",
                    "CLI 測試",
                    "--type",
                    "新增",
                    "--problem",
                    "症狀摘要\n細節",
                    "--cause",
                    "根因摘要",
                    "--change",
                    "核心改動",
                    "--change",
                    "其他改動",
                    "--change-detail",
                    "細節一\n細節二",
                ]
            )
            raw = history.parse_entries()[0]["raw"]
            self.assertIn("### 問題 - 症狀摘要", raw)
            self.assertIn("細節", raw)
            self.assertIn("細節一\n細節二", raw)
            self.assertIn("### 根因 - 根因摘要", raw)
            self.assertIn("### 修改 - 核心改動", raw)
            self.assertIn("- 其他改動", raw)

    def test_git_changed_files(self):
        with TempRepo() as repo:
            (repo.root / "new.txt").write_text("x", encoding="utf-8")
            self.assertIn("new.txt", history.git_changed_files())

    def test_multi_refs_multiline(self):
        with TempRepo():
            history.insert_block(
                history.build_block(
                    "2026.04.01", "多筆相關文件", "功能", "", refs=["[A](a.md)", "[B](b.md)", "[C](c.md)"]
                )
            )
            raw = history.parse_entries()[0]["raw"]
            self.assertIn("**相關文件**:\n\n- [A](a.md)", raw)  # 標籤與清單間空行（MD032）
            self.assertIn("- [C](c.md)", raw)

    def test_history_starts_with_h1(self):
        # 沒有 H1 的舊檔，寫入後要自動補上（markdownlint MD041）。
        with TempRepo() as repo:
            p = repo.root / "Docs" / "ChangeHistory.md"
            p.write_text(SAMPLE.replace("# 變更歷史\n\n", ""), encoding="utf-8")
            history.insert_block(history.build_block("2026.05.01", "H1", "功能", ""))
            self.assertTrue(history.read_history().startswith("# ChangeHistory\n"))

    def test_backfill_dates_from_git(self):
        # 沒有日期的條目 → 用「首次加入的 commit」時間補上日期。
        with TempRepo() as repo:
            p = repo.root / "Docs" / "ChangeHistory.md"
            p.write_text("# H\n\n## 沒有日期的條目\n\n內容\n", encoding="utf-8")
            _git(repo.root, "add", "-A")
            _git(repo.root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x")
            r = backfill.backfill(apply=False)
            self.assertEqual(r["converted"], 1)
            self.assertEqual(r["items"][0][0], "ok")
            self.assertRegex(r["items"][0][2], r"^## \d{4}\.\d{2}\.\d{2} \d{2}:\d{2} 沒有日期的條目$")

    def test_backfill_strip_number(self):
        # --strip-number 要去掉子標題的編號（含 73a. 與 4.1 兩種寫法），即使是已日期式條目。
        with TempRepo() as repo:
            p = repo.root / "Docs" / "ChangeHistory.md"
            p.write_text(
                "# H\n\n## 2026.01.01 10:00 舊\n\n### 4.1 恢復速度加快\n\n"
                "### 4.2 Zero-Byte\n\n### 73a. 動機\n",
                encoding="utf-8",
            )
            backfill.backfill(apply=True, strip_number=True)
            t = p.read_text(encoding="utf-8")
            for kept in ("### 恢復速度加快", "### Zero-Byte", "### 動機"):
                self.assertIn(kept, t)
            self.assertNotIn("### 4.1", t)
            self.assertNotIn("### 73a.", t)

    def test_backfill_removes_declared_time_without_double_blank(self):
        # 移除 **時間** 行時不應留下連續空行（markdownlint MD012）。
        with TempRepo() as repo:
            p = repo.root / "Docs" / "ChangeHistory.md"
            p.write_text(
                "# H\n\n## 12. 標題\n\n**時間**：2026/01/02 10:00:00\n\n**檔案**：\n\n- a\n", encoding="utf-8"
            )
            _git(repo.root, "add", "-A")
            _git(repo.root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x")
            backfill.backfill(apply=True)
            t = p.read_text(encoding="utf-8")
            self.assertIn("## 2026.01.02 10:00 標題", t)
            self.assertNotIn("**時間**", t)
            self.assertNotIn("\n\n\n", t)

    def test_missing_history_is_graceful(self):
        # 沒有 ChangeHistory.md 時回空、不中斷；insert_block 會自動建立（含父目錄）。
        with TempRepo() as repo:
            (repo.root / "Docs" / "ChangeHistory.md").unlink()
            self.assertEqual(history.parse_entries(), [])
            history.insert_block(history.build_block("2026.03.01", "第一筆", "功能", ""))
            self.assertEqual(history.parse_entries()[0]["title"], "第一筆")


class IndexTests(unittest.TestCase):
    def test_roots_and_symbols(self):
        with TempRepo() as repo:
            self.assertEqual(index.roots(), {"app": repo.root.resolve()})
            data = index.snapshot()
            self.assertTrue(any(s["name"] == "Thing" for s in data["symbols"]))
            self.assertEqual(data["lockedPackages"], [{"identity": "x", "revision": "abc123"}])

    def test_dedupe_declarations_prefers_dts(self):
        def sym(file, name, kind):
            return {"file": file, "name": name, "kind": kind, "repo": "app"}

        decl = sym("src/foo.d.ts", "foo", "func")
        impl = sym("src/foo.js", "foo", "func")
        other = sym("src/bar.js", "bar", "func")
        self.assertEqual(index._dedupe_declarations([decl, impl, other]), [decl, other])

    def test_snapshot_prefers_dts_over_js(self):
        with TempRepo() as repo:
            (repo.root / "Sources" / "foo.d.ts").write_text(
                "export declare function foo(): void;\n", encoding="utf-8"
            )
            (repo.root / "Sources" / "foo.js").write_text("export function foo() {}\n", encoding="utf-8")
            data = index.snapshot()
            foos = [symbol for symbol in data["symbols"] if symbol["name"] == "foo"]
            self.assertEqual(len(foos), 1)
            self.assertEqual(foos[0]["file"], "Sources/foo.d.ts")

    def test_safe_file_missing_explains_path(self):
        with TempRepo():
            with self.assertRaises(ValueError) as ctx:
                index.safe_file("app", "Docs/missing.md")
            message = str(ctx.exception)
            self.assertIn("檔案不存在", message)
            self.assertIn("Docs/missing.md", message)

    def test_bad_feature_keeps_other_index_data(self):
        with TempRepo() as repo:
            features = repo.root / "Docs" / "development" / "features.json"
            features.parent.mkdir(parents=True)
            features.write_text(
                '{"features":[{"name":"Broken","files":["Docs/missing.md"]}]}',
                encoding="utf-8",
            )
            config.reset()
            config.load(repo.root)
            with self.assertRaises(ValueError) as ctx:
                index.validate()
            message = str(ctx.exception)
            self.assertIn("Broken", message)
            self.assertIn("Docs/missing.md", message)
            data = index.snapshot()
            self.assertEqual(data["features"], [])
            self.assertIn("Broken", data["featureError"])
            self.assertTrue(data["documents"])

    def test_glob_re(self):
        dist = index._glob_re("**/dist/**")
        self.assertTrue(dist.match("a/b/dist/c.js"))
        self.assertTrue(dist.match("dist/c.js"))
        self.assertFalse(dist.match("a/b/c.js"))
        mini = index._glob_re("*.min.js")
        self.assertTrue(mini.match("a.min.js"))
        self.assertFalse(mini.match("a/b.min.js"))

    def test_scanners(self):
        js = "export function foo() {}\nclass Bar {}\nexport const BAZ = () => {}"
        js_names = [s["name"] for s in index.scan_symbols(js, "app", "a.js")]
        self.assertIn("foo", js_names)
        self.assertIn("Bar", js_names)
        self.assertIn("BAZ", js_names)
        ts = (
            "export declare class KickWebSocket {\n"
            "  connect(channel: string): void;\n  readonly ready: boolean;\n}\n"
            "export declare function create(): void;"
        )
        ts_names = [s["name"] for s in index.scan_symbols(ts, "app", "k.d.ts")]
        for expected in ("KickWebSocket", "connect", "ready", "create"):
            self.assertIn(expected, ts_names)
        py = "def alpha():\n    pass\nclass Beta:\n    pass"
        py_names = [s["name"] for s in index.scan_symbols(py, "app", "a.py")]
        self.assertIn("alpha", py_names)
        self.assertIn("Beta", py_names)
        c = "class Foo {};\nstruct Pt { int x; };\nvoid setup() {\n}\nint add(int a, int b);"
        c_names = [s["name"] for s in index.scan_symbols(c, "app", "a.cpp")]
        for expected in ("Foo", "Pt", "setup", "add"):
            self.assertIn(expected, c_names)
        cases = {
            "a.kt": (
                "data class User(val id: Int)\nfun greet(name: String): String {\n return name\n}\ninterface Repo",
                ("User", "greet", "Repo"),
            ),
            "a.java": (
                "public class Main {\n  public static void main(String[] a) {\n  }\n}\ninterface Svc",
                ("Main", "main", "Svc"),
            ),
            "a.go": (
                "type Server struct {\n}\nfunc (s *Server) Handle() {\n}\nfunc New() {}",
                ("Server", "Handle", "New"),
            ),
            "a.rs": ("pub struct Config {\n}\npub fn run() {\n}\nimpl Config {\n}", ("Config", "run")),
            "a.cs": (
                "public class Api {\n  public void Get() {\n  }\n}\ninterface IApi",
                ("Api", "Get", "IApi"),
            ),
            "a.rb": (
                "class Widget\n  def render(x)\n  end\n  def self.build\n  end\nend\nmodule Util",
                ("Widget", "render", "build", "Util"),
            ),
            "a.dart": (
                "class HomePage {\n}\nmixin Logger {\n}\nvoid main() {\n}\nFuture<void> fetch() async {\n}",
                ("HomePage", "Logger", "main", "fetch"),
            ),
        }
        for fname, (src, expected) in cases.items():
            names = [s["name"] for s in index.scan_symbols(src, "app", fname)]
            for name in expected:
                self.assertIn(name, names, "%s 少了 %s" % (fname, name))
        self.assertEqual(index.scan_symbols("x = 1", "app", "a.rb"), [])  # 未支援 → 空

    def test_validate_absent_features(self):
        with TempRepo():
            self.assertEqual(index.validate(), [])  # 沒有 features.json → 空清單

    def test_rel_path(self):
        with TempRepo() as repo:
            self.assertEqual(index.rel_path(repo.root / "Docs/ChangeHistory.md"), "Docs/ChangeHistory.md")
            self.assertIsNone(index.rel_path(repo.root.parent / "outside.md"))  # root 外 → None
            self.assertIsNone(index.rel_path(None))

    def test_snapshot_contexts(self):
        # 前端渲染 markdown 需要「來源文件脈絡」以改寫相對連結。
        with TempRepo():
            data = index.snapshot()
            self.assertEqual(data["contexts"]["history"], {"repo": "app", "path": "Docs/ChangeHistory.md"})
            self.assertEqual(data["contexts"]["features"]["path"], "Docs/development/features.json")

    def test_routes(self):
        with TempRepo():
            code, body, mime = index.route("/development/data", "")
            self.assertEqual(code, 200)
            self.assertIn("application/json", mime)
            self.assertIn("repos", json.loads(body))
            self.assertEqual(index.route("/development/diff", "repo=app&worktree=1")[0], 200)
            self.assertEqual(index.route("/development/diff", "repo=app&hash=zzz")[0], 400)
            self.assertEqual(index.route("/development/file", "repo=app&path=../x")[0], 400)


class CommunityTests(unittest.TestCase):
    SAMPLE = (
        "# 社群與開發交流\n\n## Discord 群\n交流使用心得、討論開發問題。\n"
        "[加入 Discord →](https://discord.gg/abc)\n\n## Twitch 直播\n追蹤直播。\n"
        "[前往 Twitch →](https://www.twitch.tv/x)\n"
    )

    def test_parse(self):
        data = community.parse(self.SAMPLE)
        self.assertEqual(data["title"], "社群與開發交流")
        self.assertEqual([c["title"] for c in data["cards"]], ["Discord 群", "Twitch 直播"])
        self.assertEqual(
            data["cards"][0]["action"], {"text": "加入 Discord →", "href": "https://discord.gg/abc"}
        )
        self.assertEqual(data["cards"][0]["body"], "交流使用心得、討論開發問題。")  # 行動連結行已移除

    def test_action_link_is_standalone_line_only(self):
        # 行內連結不算行動按鈕，會留在說明中。
        data = community.parse("## A\n加入我們的 [Discord](https://x) 一起討論。\n")
        self.assertIsNone(data["cards"][0]["action"])
        self.assertIn("[Discord](https://x)", data["cards"][0]["body"])

    def test_missing_file_hidden(self):
        with TempRepo():
            self.assertIsNone(community.load())  # 無檔 → 不顯示
            self.assertEqual(community.html_block(None), "")

    def test_html_block_escapes(self):
        block = community.html_block(community.parse("# A & B\n## <x>\n<img>\n[<a>](https://x/?a=1&b=2)\n"))
        self.assertIn("A &amp; B", block)
        self.assertIn("&lt;x&gt;", block)
        self.assertIn("[&lt;a&gt;](https://x/?a=1&amp;b=2)", block)  # 行動連結以 markdown 內嵌（前端解析）
        self.assertIn("&lt;img&gt;", block)

    def test_write_template(self):
        with TempRepo() as repo:
            path, created = community.write_template()
            self.assertTrue(created)
            self.assertEqual(path, repo.root / "Docs/community.md")
            self.assertTrue(path.read_text(encoding="utf-8").startswith("# "))
            self.assertFalse(community.write_template()[1])  # 已存在 → 不覆蓋

    def test_template_is_markdownlint_clean(self):
        # MD041（首行 H1）、MD022（標題前後空行）、MD047（結尾單一換行）。
        text = community.template()
        lines = text.split("\n")
        self.assertTrue(lines[0].startswith("# "))
        self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"))
        for i, line in enumerate(lines):
            if line.startswith("#"):
                self.assertEqual(lines[i - 1] if i else "", "", "標題前需空行（MD022）：" + line)
                self.assertTrue(i + 1 < len(lines) and lines[i + 1] == "", "標題後需空行（MD022）：" + line)


class AssetTests(unittest.TestCase):
    def test_default_asset(self):
        config.reset()
        self.assertIn("--accent", assets.read("theme.css"))

    def test_diff_lines_use_subtle_tint_and_edge_bar(self):
        css = assets.read("dev.css")
        self.assertIn("rgba(16, 185, 129, .09)", css)
        self.assertIn("inset 3px 0 0", css)

    def test_diff_resets_block_comment_state_at_hunks(self):
        self.assertIn('cls === "d-hunk"', assets.read("dev.js"))
        self.assertIn('classList.contains("d-hunk")', assets.read("static_commit.html"))

    def test_top_button_binds_after_dom_ready(self):
        # #totop 在這些模板中排在 script 之後；若在 script 內直接查詢會拿到 null。
        theme = assets.read("theme.js")
        self.assertIn("function bindTop", theme)
        self.assertIn("bindTop();", theme)
        for name in (
            "dev.html",
            "static_commit.html",
            "static_dev.html",
            "static_repos.html",
            "static_symbols.html",
        ):
            self.assertNotIn('getElementById("totop")', assets.read(name), name)

    def test_override_wins(self):
        with tempfile.TemporaryDirectory() as d:
            override = Path(d)
            (override / "theme.css").write_text("/* custom */", encoding="utf-8")
            cfg = config.load()
            original = cfg.assets
            cfg.assets = override
            try:
                self.assertEqual(assets.read("theme.css"), "/* custom */")
                self.assertIn("#tabs", assets.read("dev.css"))  # 未覆寫者仍用預設
            finally:
                cfg.assets = original


class VersionTests(unittest.TestCase):
    def test_source_version_matches_pyproject(self):
        # 以原始碼執行時版號須等於 pyproject（不被環境中殘留的舊安裝誤導）。
        import re

        import changelogkit

        text = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(changelogkit.__version__, match.group(1))


class I18nTests(unittest.TestCase):
    def test_lookup_and_fallback(self):
        from changelogkit import i18n

        i18n.set_language("en")
        self.assertEqual(i18n.t("cli.list.help"), "Search entries (CLI)")
        i18n.set_language("zh-TW")
        self.assertEqual(i18n.t("cli.list.help"), "檢索紀錄（CLI）")
        self.assertEqual(i18n.t("nope.key"), "nope.key")
        i18n.set_language(None)

    def test_available_locales(self):
        from changelogkit import i18n

        self.assertIn("zh-TW", i18n.available())
        self.assertIn("en", i18n.available())


class I18nKeyTests(unittest.TestCase):
    """確保程式／HTML／JS 用到的 i18n key 都有定義，且各語系不缺 key（避免少翻）。"""

    @classmethod
    def setUpClass(cls):
        import re

        root = Path(__file__).resolve().parents[1] / "src" / "changelogkit"
        cls.catalogs = {
            p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (root / "lang").glob("*.json")
        }
        used = set()
        for path in list(root.glob("*.py")) + list((root / "scanners").glob("*.py")):
            text = path.read_text(encoding="utf-8")
            used |= set(re.findall(r'i18n\.t\(\s*"([\w.]+)"', text))
            used |= set(re.findall(r'(?<![\w.])t\(\s*"([\w.]+)"', text))
        for path in (root / "assets").glob("*.html"):
            used |= set(re.findall(r"\{\{t\.([\w.]+)\}\}", path.read_text(encoding="utf-8")))
        for path in (root / "assets").glob("*.js"):
            used |= set(re.findall(r'CK_T\(\s*"([\w.]+)"', path.read_text(encoding="utf-8")))
        cls.used = used

    def test_reference_defines_used_keys(self):
        missing = sorted(k for k in self.used if k not in self.catalogs["en"])
        self.assertEqual(missing, [], "用到但 en 未定義的 key：" + ", ".join(missing))

    def test_locales_not_drifted(self):
        reference = self.catalogs["en"]
        for name, catalog in self.catalogs.items():
            missing = sorted(k for k in reference if k not in catalog)
            self.assertEqual(missing, [], "%s 缺少 en 有的 key：%s" % (name, ", ".join(missing)))

    def test_auto_doc_group_titles(self):
        for key in ("docs.auto.dev", "docs.auto.guide", "docs.auto.ops", "docs.auto.design"):
            for name, catalog in self.catalogs.items():
                self.assertIn(key, catalog, "%s 缺少 %s" % (name, key))


if __name__ == "__main__":
    unittest.main()
