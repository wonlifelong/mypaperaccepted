"""SeedLit public-facing search and source documentation."""
import html
import time

import streamlit as st

from seedlit.config import ROOT
from seedlit.exports import make_bib, make_ris
from seedlit.public import MAX_LINES, MAX_RESULTS, OA_SOURCES, PUBLIC_SOURCES, export_public_csv, search_public
from seedlit.sources import TYPES

st.set_page_config(page_title="SeedLit · 跨学科文献检索", page_icon="📚", layout="wide")
st.html("""
<style>
[data-testid="stMainBlockContainer"]{max-width:1180px;padding-top:2rem}
.sl-result{border-collapse:collapse;width:100%;min-width:700px}
.sl-result th,.sl-result td{text-align:left;vertical-align:top;padding:.7rem;border-bottom:1px solid rgba(128,128,128,.3)}
.sl-result th:first-child{width:48%}
.sl-result .sl-byline{font-size:.84rem;opacity:.8;margin-top:.35rem}
.sl-results{overflow:auto}
</style>
""")


def text(value):
    return html.escape(str(value or ""), quote=True).replace("$", "&#36;")


def link(label, url):
    if not url:
        return text(label)
    return f'<a href="{text(url)}" target="_blank" rel="noopener noreferrer">{text(label)}</a>'


def show_results(papers, report, oa_only):
    errors = [
        f"{s['source']} · {q['raw']} · {b['error']}"
        for q in report for s in q["sources"] for b in s["branches"] if b["error"]
    ]
    if errors:
        st.warning("部分来源未完成检索。以下结果来自本次成功返回的记录。")
    if papers:
        st.subheader(f"{len(papers)} 条去重结果")
        if oa_only:
            st.caption("本次检索仅保留数据源标记为 OA 的文献。")
        a, b, c = st.columns(3)
        refs = [dict(p, abstract="", keywords=[]) for p in papers]
        a.download_button("下载 CSV", export_public_csv(papers), "seedlit.csv", "text/csv", on_click="ignore")
        b.download_button("下载 RIS", make_ris(refs), "seedlit.ris", "application/x-research-info-systems", on_click="ignore")
        c.download_button("下载 BibTeX", make_bib(refs), "seedlit.bib", "application/x-bibtex", on_click="ignore")
        rows = []
        for p in papers:
            author_list = p["authors"][:4]
            byline = " · ".join(filter(None, [", ".join(author_list) + (" 等" if len(p["authors"]) > 4 else ""), p["journal"]]))
            if p["oa_sources"]:
                access = link("查阅 OA 来源", p["oa_url"]) if p["oa_url"] else "来源标记为 OA"
                access += '<div class="sl-byline">' + text("、".join(p["oa_sources"])) + "</div>"
            else:
                access = "尚无 OA 标记"
            rows.append(
                f"<tr><td>{link(p['title'], p['url'])}<div class='sl-byline'>{text(byline)}</div></td>"
                f"<td>{text(p['year']) or '—'}</td><td>{access}</td>"
                f"<td>{text('、'.join(p['sources']))}</td></tr>"
            )
        st.html("<div class='sl-results'><table class='sl-result'><thead><tr>"
                "<th scope='col'>标题与出处</th><th scope='col'>年份</th><th scope='col'>获取全文</th>"
                "<th scope='col'>书目来源</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>")
    elif errors:
        st.info("本轮没有取得可展示的记录。可稍后重试或改选数据源。")
    else:
        st.info("未取得符合当前条件的记录。可调整关键词或筛选条件。")
    with st.expander("查看来源与检索统计", expanded=bool(errors)):
        st.dataframe([
            {"检索词": q["raw"], "来源": s["source"], "服务端候选": str(b["hits"]) if b["hits"] is not None else "—",
             "实际拉取": b["fetched"], "匹配条目": b["matched"], "状态": b["error"] or "完成"}
            for q in report for s in q["sources"] for b in s["branches"]
        ], hide_index=True, width="stretch")
        st.caption("各数据库的候选统计可能重叠，本页按 DOI 等字段去重。")


st.title("SeedLit")
def keep_selection():
    state = st.session_state
    if state["page"] is None:
        state["page"] = state.get("last_page", "文献检索")
    else:
        state["last_page"] = state["page"]


nav = st.segmented_control("页面", ["文献检索", "关于、版权与教程"], default="文献检索",
                          key="page", on_change=keep_selection, selection_mode="single", label_visibility="collapsed")
if nav == "关于、版权与教程":
    st.markdown((ROOT / "docs" / "关于SeedLit.md").read_text(encoding="utf-8"))
else:
    st.subheader("跨学科文献检索")
    st.caption("查找学术文献、查看开放获取来源，并导出书目。")
    examples = {
        "人工智能": '"large language models" AND education',
        "能源": '"solid-state batteries"',
        "社会科学": '"social capital" AND migration',
        "林木种苗": '"Quercus gilva" OR "Cyclobalanopsis gilva"',
    }
    with st.expander("试用检索式"):
        cols = st.columns(len(examples))
        for col, (label, query) in zip(cols, examples.items()):
            if col.button(label):
                st.session_state["public_query"] = query
    oa_only = st.toggle("仅看数据源标记的 OA 文献", key="public_oa")
    available = OA_SOURCES if oa_only else PUBLIC_SOURCES
    source_key = "public_oa_sources" if oa_only else "public_all_sources"
    with st.form("public_search"):
        queries = st.text_area(f"检索词（每行一个，最多 {MAX_LINES} 行）", key="public_query",
                               placeholder='"large language models" AND education', max_chars=1800, height=110)
        sources = st.multiselect("数据源", available, default=list(available), key=source_key)
        a, b, c, d = st.columns([1, 1, 1.2, 1])
        start = a.number_input("起始年份", 1000, 2200, value=None)
        end = b.number_input("结束年份", 1000, 2200, value=None)
        kind = c.selectbox("文献类型", ["", *TYPES], format_func=lambda k: TYPES.get(k, "不限"))
        limit = d.number_input("结果数上限", 1, MAX_RESULTS, value=20)
        submitted = st.form_submit_button("检索", type="primary")
    st.caption("支持双引号短语及 AND、OR、NOT（不区分大小写）。OA 按单篇文献判断，具体权限见来源页。")
    if submitted:
        if time.monotonic() < st.session_state.get("search_after", 0):
            st.info("请等待几秒后再发起检索。")
        else:
            progress = st.progress(0, text="连接学术数据源…")
            try:
                papers, report = search_public(queries, sources, start, end, kind, int(limit), oa_only,
                    lambda done, _, source: progress.progress(done, text=f"正在接收 {source} 的结果"))
                st.session_state["public_results"] = (papers, report, oa_only)
                st.session_state["search_after"] = time.monotonic() + 3
            except (ValueError, TypeError) as e:
                st.error(str(e))
            finally:
                progress.empty()
    if last := st.session_state.get("public_results"):
        if last[2] != oa_only:
            st.info("已切换 OA 条件。点击「检索」应用新的范围。")
        else:
            show_results(*last)

