import json
import os
from pathlib import Path
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
SETTINGS_KEYS = (
    "CONTACT_EMAIL", "OPENALEX_API_KEY", "SEMANTIC_SCHOLAR_API_KEY",
    "HTTP_TIMEOUT", "HTTP_RETRIES", "SEEDLIT_DB", "SEEDLIT_OA_PROXY_HOSTS",
    "LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL",
)


def settings():
    file = dotenv_values(ROOT / ".env")
    return {k: os.environ.get(k, file.get(k) or "") for k in SETTINGS_KEYS}


def default_profile():
    return json.loads((ROOT / "config" / "seed.json").read_text(encoding="utf-8"))


def db_path():
    return ROOT / (settings()["SEEDLIT_DB"] or "data/seedlit.sqlite3")


def validate_profile(p):
    from .query import norm
    if not isinstance(p, dict) or not isinstance(p.get("name"), str) or not p["name"].strip():
        raise ValueError("配置需要名称。")

    def strings(items):
        return isinstance(items, list) and bool(items) and all(
            isinstance(t, str) and t.strip() for t in items
        )

    seen = set()
    for g in p["synonyms"]:
        if not strings(g["terms"]) or not str(g.get("source", "")).strip():
            raise ValueError("同义词组需要词条和来源。")
        for t in g["terms"]:
            if norm(t) in seen or any(c in t for c in '"“”\r\n'):
                raise ValueError("同义词不能包含引号、换行或重复词条。")
            seen.add(norm(t))
    for k in ("rules", "methods", "composition"):
        if not isinstance(p[k], list):
            raise ValueError(f"{k} 必须为列表。")
    ids = set()
    for f in p["methods"] + p["composition"]:
        if not isinstance(f["id"], str) or not f["id"].isascii() or not f["id"].replace("_", "").isalnum() or f["id"] in ids:
            raise ValueError("字段 ID 必须唯一，且仅含英文字母、数字或下划线。")
        if not isinstance(f["label"], str) or not f["label"].strip() or not strings(f["keywords"]):
            raise ValueError("提取字段需要名称和中英文关键词。")
        ids.add(f["id"])
    for r in p["rules"]:
        if r["grade"] not in "ABCD" or len(r["grade"]) != 1 or not str(r.get("label", "")).strip():
            raise ValueError("分级规则需有名称和 A/B/C/D 等级。")
        if not r["all"] or not all(strings(group) for group in r["all"]):
            raise ValueError("分级规则至少需要一组关键词。")
        if "types" in r and not strings(r["types"]):
            raise ValueError("types 必须为非空文献类型列表。")
    if not isinstance(p["species"], list) or (p["species"] and not strings(p["species"])):
        raise ValueError("species 必须为词条列表。")
    return p


def classify(paper, profile):
    from .query import contains
    fields = [paper["title"], paper.get("abstract", ""), *paper.get("keywords", [])]
    found_species = [t for t in profile["species"] if any(contains(f, t) for f in fields)]
    for rule in profile["rules"]:
        if rule.get("types") and paper.get("type") not in rule["types"]:
            continue
        matched = [
            [t for t in group if any(contains(f, t) for f in fields)]
            for group in rule["all"]
        ]
        if all(matched):
            return rule["grade"], rule["label"] + "；命中：" + " / ".join(
                "、".join(g) for g in matched
            ), found_species
    return "待人工审核", "现有标题、摘要或关键词未满足任何完整分级规则。", found_species

