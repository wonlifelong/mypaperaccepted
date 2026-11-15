"""Public discovery without opening the personal library or retaining full text."""
import csv
import io
from contextlib import closing
from threading import BoundedSemaphore

from .config import settings
from .exports import csv_safe
from .service import criteria_for, run_search

from .store import Store

PUBLIC_SOURCES = ("OpenAlex", "Crossref", "Europe PMC")
OA_SOURCES = ("OpenAlex", "Europe PMC")
MAX_LINES = 3
MAX_RESULTS = 30
PUBLIC_PROFILE = {"name": "跨学科检索", "synonyms": [], "rules": [], "species": []}
ACTIVE_SEARCHES = BoundedSemaphore(2)

PUBLIC_FIELDS = (
    "id", "title", "authors", "year", "journal", "type", "doi", "url", "oa_url", "oa_sources", "sources",
)


def search_public(queries, sources, start, end, kind, limit, oa_only, progress=None):
    allowed = OA_SOURCES if oa_only else PUBLIC_SOURCES
    if not sources or any(source not in allowed for source in sources):
        raise ValueError("请选择此检索模式支持的数据源。")
    if sum(bool(q.strip()) for q in queries.splitlines()) > MAX_LINES:
        raise ValueError(f"每次最多输入 {MAX_LINES} 行检索词。")
    if not 1 <= limit <= MAX_RESULTS:
        raise ValueError(f"每次最多显示 {MAX_RESULTS} 条结果。")
    criteria = criteria_for(queries, sources, start, end, kind, limit, "仅原词", PUBLIC_PROFILE)
    criteria["oa_only"] = oa_only
    if "Crossref" in sources:
        from .query import crossref_branches, parse

        for query in criteria["effective"]:
            if len(crossref_branches(parse(query))) > 4:
                raise ValueError("Crossref 查询最多支持 4 个候选分支。请拆成多次搜索或换用 OpenAlex。")

    if not ACTIVE_SEARCHES.acquire(blocking=False):
        raise ValueError("当前检索任务较多，请稍后重试。")
    try:
        config = settings()
        config["HTTP_RETRIES"] = "1"
        with closing(Store(None)) as store:
            report = run_search(store, config, criteria, progress)
            papers = store.get_papers(PUBLIC_PROFILE, report["ids"])
            return [{key: paper[key] for key in PUBLIC_FIELDS} for paper in papers], report["queries"]
    finally:
        ACTIVE_SEARCHES.release()


def export_public_csv(papers):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["标题", "作者", "年份", "期刊或出版物", "DOI", "文献链接", "OA 来源标记", "OA 入口", "书目来源"])
    for paper in papers:
        writer.writerow(map(csv_safe, [
            paper["title"], "；".join(paper["authors"]), paper["year"], paper["journal"],
            paper["doi"], paper["url"], "；".join(paper["oa_sources"]), paper["oa_url"], "；".join(paper["sources"]),
        ]))
    return stream.getvalue().encode("utf-8-sig")

