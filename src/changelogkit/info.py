"""執行時設定與實際路徑摘要。

``capabilities`` 回答「這個版本支援什麼」；``info`` 回答「這個 repo 現在實際讀什麼」。
輸出只用 :func:`config.load` 已解析的結果，不重新猜測相對路徑或預設值。
"""

import json
import shutil
import sys
from pathlib import Path

from . import assets, buildinfo, config

SCHEMA = 1


def _existing(path):
    """路徑是否存在且是檔案；``None`` 視為不存在。"""
    return bool(path and path.is_file())


def snapshot():
    """回傳目前工作目錄解析出的設定與路徑；可直接序列化為 JSON。"""
    cfg = config.load()
    config_path = cfg.root / config.CONFIG_NAME
    config_found = config_path.is_file()
    features = cfg.features

    return {
        "schema": SCHEMA,
        "tool": "changelogkit",
        "version": buildinfo.version(),
        "install": {
            "version": buildinfo.version(),
            "python": sys.executable,
            "module": str(Path(__file__).resolve().parent),
            "pathCommand": shutil.which("changelogkit"),
            "argv0": sys.argv[0],
        },
        "repoRoot": str(cfg.root),
        "config": {
            "path": str(config_path) if config_found else None,
            "found": config_found,
        },
        "history": {
            "path": str(cfg.history),
            "exists": cfg.history.is_file(),
        },
        "features": {
            "path": str(features) if features else None,
            "exists": _existing(features),
        },
        "assets": {
            "override": str(cfg.assets) if cfg.assets else None,
            "overrideExists": bool(cfg.assets and cfg.assets.is_dir()),
            "default": str(assets.ASSETS),
            "defaultExists": assets.ASSETS.is_dir(),
        },
        "sources": [
            {
                "name": source.name,
                "path": str(source.path),
                "exists": source.path.is_dir(),
            }
            for source in cfg.sources
        ],
    }


def dumps():
    """輸出穩定的 JSON；技能與腳本應使用這個格式。"""
    return json.dumps(snapshot(), ensure_ascii=False, indent=2)


def render():
    """人類可讀摘要；缺少檔案也照實顯示，不猜測替代路徑。"""
    data = snapshot()
    config_text = data["config"]["path"] or "none (defaults)"
    override = data["assets"]["override"]
    override_state = (
        "exists" if data["assets"]["overrideExists"] else "not set" if not override else "missing"
    )
    install = data["install"]
    lines = [
        "install:   %s" % install["version"],
        "           python=%s" % install["python"],
        "           module=%s" % install["module"],
        "           command=%s" % (install["pathCommand"] or "not on PATH"),
        "repo:      %s" % data["repoRoot"],
        "config:    %s" % config_text,
        "history:   %s  (%s)"
        % (data["history"]["path"], "exists" if data["history"]["exists"] else "missing"),
        "features:  %s  (%s)"
        % (
            data["features"]["path"] or "none",
            "exists" if data["features"]["exists"] else "missing",
        ),
        "assets:    override=%s  (%s)" % (override or "none", override_state),
        "           default=%s  (%s)"
        % (
            data["assets"]["default"],
            "exists" if data["assets"]["defaultExists"] else "missing",
        ),
        "sources:",
    ]
    for source in data["sources"]:
        state = "exists" if source["exists"] else "missing"
        lines.append("  %-8s %s  (%s)" % (source["name"], source["path"], state))
    return "\n".join(lines)
