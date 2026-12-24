"""Portable bibliographies."""
import csv
import hashlib
import io
import re

from text_unidecode import unidecode

from .model import doi_key
from .query import norm

META = ("序号", "相关性", "标题", "年份", "期刊", "作者", "研究物种", "DOI", "核验状态", "全文状态", "来源", "真实链接", "分级依据", "备注", "摘要")


def row(p):
    return (p["id"], p["grade"], p["title"], p["year"], p["journal"], "; ".join(p["authors"]),
            "; ".join(p["species"]), p["doi"], p["status"], "已保存 PDF" if p["filename"] else "未获取",
            "; ".join(p["sources"]), p["url"], p["reason"], p["note"], p["abstract"])


def csv_safe(val):
    if isinstance(val, str) and val.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + val
    return val


def make_csv(papers):
    out = io.StringIO(newline="")
    w = csv.writer(out)
    w.writerow(META)
    for p in papers:
        w.writerow([csv_safe(v) for v in row(p)])
    return out.getvalue().encode("utf-8-sig")


def _risline(value):
    return " ".join(str(value or "").split())


RIS_TYPES = {"article": "JOUR", "review": "JOUR", "preprint": "UNPB", "conference": "CPAPER",
             "book": "BOOK", "thesis": "THES"}
BIB_TYPES = {"article": "article", "review": "article", "preprint": "unpublished",
             "conference": "inproceedings", "book": "book", "thesis": "phdthesis"}


def make_ris(papers):
    blocks = []
    for p in papers:
        pairs = [("TY", RIS_TYPES.get(p["type"], "GEN")), ("TI", p["title"])]
        pairs.extend(("AU", a) for a in p["authors"])
        pairs.extend([("PY", p["year"]), ("JO", p["journal"]), ("DO", p["doi"]),
                      ("AB", p["abstract"]), ("UR", p["url"])])
        pairs.extend(("KW", k) for k in p["keywords"])
        blocks.append("\r\n".join(f"{k}  - {_risline(v)}" for k, v in pairs if _risline(v)) + "\r\nER  - \r\n")
    return "\r\n".join(blocks).encode("utf-8")


def _tex(value):
    mapping = dict(zip("\\{}%&#_$~^", (
        r"\textbackslash{}", r"\{", r"\}", r"\%", r"\&", r"\#", r"\_", r"\$",
        r"\textasciitilde{}", r"\textasciicircum{}",
    )))
    return "".join(mapping.get(ch, ch) for ch in _risline(value))


def _citation_key(p):
    author = (p["authors"] or [""])[0].strip()
    if "," in author:
        surname = author.split(",", 1)[0]
    elif re.fullmatch(r"[一-鿿]+", author):
        surname = author[0]
    else:
        surname = (author.split() or [""])[-1]
    prefix = re.sub("[^a-z]", "", unidecode(surname).lower()) or "anon"
    year = str(p["year"])
    identity = doi_key(p["doi"]) or norm(p["doi"]) or norm(p["title"])
    digest = hashlib.sha256(identity.encode()).hexdigest()[:6]
    return prefix + (year if re.fullmatch("[0-9]{4}", year) else "nd") + digest


def make_bib(papers):
    counts = {}
    blocks = []
    for p in papers:
        kind = BIB_TYPES.get(p["type"], "misc")
        periodical = "booktitle" if kind == "inproceedings" else ("journal" if kind == "article" else "howpublished")
        fields = {"title": p["title"], "author": " and ".join(p["authors"]), "year": p["year"],
                  periodical: p["journal"], "doi": p["doi"], "url": p["url"], "abstract": p["abstract"],
                  "keywords": ", ".join(p["keywords"])}
        body = ",\n".join("  " + k + " = {" + _tex(v) + "}" for k, v in fields.items() if _risline(v))
        base = _citation_key(p)
        counts[base] = count = counts.get(base, 0) + 1
        key = base if count == 1 else f"{base}_{count}"
        blocks.append(f"@{kind}{{{key},\n{body}\n}}")
    return ("\n\n".join(blocks) + ("\n" if blocks else "")).encode("utf-8")


def make_excel(papers, store, profile):
    raise NotImplementedError("公用版不包含本地证据工作台，请使用 CSV、RIS 或 BibTeX 导出。")
