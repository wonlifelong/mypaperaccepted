import re
import unicodedata
from urllib.parse import unquote, urlsplit
from .query import norm

STATUSES = ("DOI及元数据已核验", "仅检索到元数据", "DOI缺失", "元数据冲突", "无法核验")
GRADES = ("A", "B", "C", "D", "待人工审核")


def doi_key(value):
    s = str(value or "").strip()
    if re.match(r"https?://", s, re.I):
        try:
            parts = urlsplit(s)
        except ValueError:
            return ""
        if parts.hostname not in {"doi.org", "dx.doi.org", "www.doi.org"}:
            return ""
        s = parts.path.lstrip("/")
    s = unquote(s)
    s = re.sub(r"^doi:\s*", "", s, flags=re.I).strip().lower()
    return s if re.fullmatch(r"10\.\d{4,9}/[^\s<>]+", s) else ""


def safe_url(value, https=False):
    try:
        s = str(value or "").strip()
        p = urlsplit(s)
        if (p.scheme in ({"https"} if https else {"http", "https"}) and p.hostname and not p.username
                and not p.password and not any(c.isspace() or ord(c) < 32 for c in s)):
            return s
    except ValueError:
        pass
    return ""


def title_key(value):
    # Preserve punctuation that distinguishes signs, versions or scientific expressions.
    return norm(value).rstrip(".")


def author_key(value):
    if "," in value:
        family, given = value.split(",", 1)
        value = given + " " + family
    return re.sub(r"\.(?=\s|$)", "", norm(value))


def fingerprint(p):
    if not (p.get("title") and p.get("year") and p.get("authors")):
        return ""
    return "\x1f".join([title_key(p["title"]), str(p["year"]), author_key(p["authors"][0])])


def json_winner(rows, lookup):
    """Merge metadata while preserving source snapshots and evidence of conflicts."""
    authority = {"Crossref": 0, "OpenAlex": 1, "Europe PMC": 2, "Semantic Scholar": 3}
    ordered = sorted(rows, key=lambda r: authority.get(r["source"], 9))
    result = {}
    for k in ("title", "doi", "year", "authors", "journal", "url", "oa_pdf"):
        result[k] = next((p[k] for p in ordered if p.get(k)), [] if k == "authors" else (None if k == "year" else ""))
    result["keywords"] = list(dict.fromkeys(k for p in ordered for k in p.get("keywords", [])))
    result["abstract"] = max([p.get("abstract", "") for p in ordered], key=len, default="")
    types = [p["type"] for p in ordered if p.get("type") not in (None, "other")]
    result["type"] = "review" if "review" in types else (types or ["other"])[0]
    result["sources"] = list(dict.fromkeys(p["source"] for p in ordered))
    open_rows = [p for p in ordered if p.get("oa_reported") or p.get("oa_pdf")]
    result["oa_sources"] = list(dict.fromkeys(p["source"] for p in open_rows))
    result["oa_url"] = next((p.get("oa_url") or p.get("oa_pdf") for p in open_rows
                             if p.get("oa_url") or p.get("oa_pdf")), "")
    same_doi = [p for p in ordered if p.get("doi") and p["doi"] == result["doi"]]
    # First-name initials and different name orders often vary across databases.
    # A shared surname can corroborate, and contradicting complete titles are visible.
    def surnames(row):
        name = row["authors"][0] if row.get("authors") else ""
        if not name:
            return set()
        if "," in name:
            return {norm(name.split(",", 1)[0])}
        parts = norm(name).replace(".", "").split()
        return {parts[0], parts[-1]} if parts else set()

    conflicts = []
    if len({p["doi"] for p in ordered if p.get("doi")}) > 1:
        conflicts.append("DOI")
    if len({title_key(p["title"]) for p in same_doi if p.get("title")}) > 1:
        conflicts.append("标题")
    if len({p["year"] for p in same_doi if p.get("year")}) > 1:
        conflicts.append("年份")
    known = [surnames(p) for p in same_doi if p.get("authors")]
    if len(known) > 1 and not set.intersection(*known):
        conflicts.append("第一作者")
    if lookup == "mismatch" and "DOI" not in conflicts:
        conflicts.append("DOI")
    corroborated = any(
        a["source"] != b["source"] and a.get("year") and a["year"] == b.get("year")
        and a.get("title") and b.get("title") and title_key(a["title"]) == title_key(b["title"])
        and bool(surnames(a) & surnames(b))
        for a in same_doi for b in same_doi
    )
    result["conflicts"] = conflicts
    if conflicts:
        result["status"] = "元数据冲突"
    elif not result["doi"]:
        result["status"] = "DOI缺失"
    elif corroborated or lookup == "confirmed":
        result["status"] = "DOI及元数据已核验"
    elif lookup == "error":
        result["status"] = "无法核验"
    else:
        result["status"] = "仅检索到元数据"
    return result

