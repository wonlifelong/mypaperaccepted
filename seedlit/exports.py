"""Portable bibliographies and evidence-aware Excel workbooks."""
import csv
import io
from itertools import chain

SHEETS = ("1_文献总表", "2_内生菌分离方法对照表", "3_内含物测定指标对照表", "4_待人工核实文献表")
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


def make_bib(papers):
    blocks = []
    for p in papers:
        kind = BIB_TYPES.get(p["type"], "misc")
        periodical = "booktitle" if kind == "inproceedings" else ("journal" if kind == "article" else "howpublished")
        fields = {"title": p["title"], "author": " and ".join(p["authors"]), "year": p["year"],
                  periodical: p["journal"], "doi": p["doi"], "url": p["url"], "abstract": p["abstract"],
                  "keywords": ", ".join(p["keywords"])}
        body = ",\n".join("  " + k + " = {" + _tex(v) + "}" for k, v in fields.items() if _risline(v))
        blocks.append(f"@{kind}{{seedlit{p['id']},\n{body}\n}}")
    return ("\n\n".join(blocks) + ("\n" if blocks else "")).encode("utf-8")


def _sheet(wb, name, headers, rows, widths):
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    ws = wb.create_sheet(name)
    for idx, values in enumerate(chain([headers], rows), 1):
        for col, value in enumerate(values, 1):
            if isinstance(value, str):
                value = ILLEGAL_CHARACTERS_RE.sub("", value)[:32767]
            c = ws.cell(idx, col, value)
            if isinstance(value, str):
                c.data_type = "s"
            if idx == 1:
                c.fill = PatternFill("solid", fgColor="154654")
                c.font = Font(color="FFFFFF", bold=True)
            c.alignment = Alignment(vertical="top", wrap_text=True)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    return ws


def make_excel(papers, store, profile):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from .evidence import basis_and_pages, field_value

    wb = Workbook()
    wb.remove(wb.active)
    widths = [10, 16, 56, 10, 26, 33, 25, 29, 24, 16, 30, 42, 36, 32, 60]
    main = _sheet(wb, SHEETS[0], META, (row(p) for p in papers), widths)
    for idx, p in enumerate(papers, 2):
        if p["url"]:
            main.cell(idx, 3).hyperlink = p["url"]
            main.cell(idx, 3).font = Font(color="125E9D", underline="single")
    values = {}
    for p in papers:
        fulltext = store.get_fulltext(p["id"], include_pdf=False) if p["filename"] else None
        basis, _ = basis_and_pages(fulltext, p["abstract"])
        values[p["id"]] = (basis, store.fields(p["id"], profile["name"]))

    for name, fields in zip(SHEETS[1:3], (profile["methods"], profile["composition"])):
        heads = ["序号", "标题", "DOI", "来源材料"]
        field_widths = [11, 54, 29, 16]
        for f in fields:
            heads += [f["label"], f["label"] + " · 审核", f["label"] + " · 页码",
                      f["label"] + " · 原句", f["label"] + " · 上下文"]
            field_widths += [34, 23, 18, 52, 58]

        def records():
            for p in papers:
                basis, stored = values[p["id"]]
                out = [p["id"], p["title"], p["doi"], "PDF" if basis.startswith("pdf:") else ("摘要" if p["abstract"] else "无")]
                for f in fields:
                    val, status, evidence = field_value(stored.get(f["id"]), basis)
                    e = evidence or {}
                    page = (e.get("page") or "摘要（无页码）") if e else ""
                    out.extend((val, status, page, e.get("quote", ""), e.get("context", "")))
                yield out

        _sheet(wb, name, heads, records(), field_widths)
    all_fields = profile["methods"] + profile["composition"]
    def pending():
        for p in papers:
            basis, stored = values[p["id"]]
            reason = []
            if p["status"] != "DOI及元数据已核验":
                reason.append(p["status"])
            if p["grade"] == "待人工审核":
                reason.append("相关性待审核")
            if any(field_value(stored.get(f["id"]), basis)[0] == "未确认" for f in all_fields):
                reason.append("存在未确认的提取字段")
            if reason:
                yield (*row(p), "；".join(reason), "、".join(p["conflicts"]), p.get("lookup_note", ""))
    _sheet(wb, SHEETS[3], (*META, "待核实事项", "冲突字段", "核验详情"), pending(), widths + [36, 26, 44])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

