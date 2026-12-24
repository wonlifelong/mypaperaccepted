from concurrent.futures import ThreadPoolExecutor

from .query import expand, parse
from .sources import API, APIError, SOURCES, TYPES


def criteria_for(queries, sources, start, end, kind, limit, mode, profile, expanded=None):
    lines = [q.strip() for q in queries.splitlines() if q.strip()]
    if not lines or len(lines) > 30:
        raise ValueError("请输入 1–30 行有效检索词。")
    if not sources or not all(s in SOURCES for s in sources):
        raise ValueError("至少选择一个可用数据源。")
    if start and end and start > end:
        raise ValueError("起始年份不能大于结束年份。")
    if kind and kind not in TYPES:
        raise ValueError("文献类型不受支持。")
    if not 1 <= limit <= 1000:
        raise ValueError("单次检索上限须在 1–1000。")
    effective = expanded if expanded is not None else [
        expand(q, profile["synonyms"]) if mode != "仅原词" else q for q in lines
    ]
    if len(effective) != len(lines):
        raise ValueError("确认后的检索式行数应与原始输入一致。")
    for q in effective:
        parse(q)
    return dict(queries=lines, effective=effective, sources=sources, start=start, end=end, kind=kind,
                limit=limit, mode=mode, profile=profile["name"])


def interleave(record_lists):
    for offset in range(max(map(len, record_lists), default=0)):
        for records in record_lists:
            if len(records) > offset:
                yield records[offset]


def run_search(store, config, criteria, progress=None, rerun_of=None):
    report = {"ids": [], "new_ids": [], "queries": [], "rerun_of": rerun_of}
    sources = criteria["sources"]
    effective = criteria["effective"]
    total = len(sources) * len(effective)
    completed = 0
    with API(config) as api, ThreadPoolExecutor(max_workers=len(sources)) as pool:
        for index, (raw, query) in enumerate(zip(criteria["queries"], effective)):
            remaining = criteria["limit"] - len(report["ids"])
            if not remaining:
                if progress:
                    progress(1.0, raw, sources[-1])
                break
            lines = len(effective) - index
            quota = (remaining + lines - 1) // lines
            take = min(quota, criteria.get("scan_limit", quota))
            node = parse(query)
            jobs = {s: pool.submit(api.fetch, s, node, criteria["start"], criteria["end"],
                                   criteria["kind"], take,
                                   criteria.get("oa_only", False)) for s in sources}
            pulled = {}
            rows = []
            for source, job in jobs.items():
                try:
                    pulled[source], branches = job.result()
                except (APIError, ValueError) as e:
                    pulled[source], branches = [], [{"query": query, "hits": None, "fetched": 0,
                                                     "matched": 0, "pages": 0, "error": str(e)}]
                rows.append({"source": source, "branches": branches})
                completed += 1
                if progress:
                    progress(completed / total, raw, source)
            ids, new = store.ingest(interleave(list(pulled.values())), cap=len(report["ids"]) + quota, retained=report["ids"])
            report["queries"].append({"raw": raw, "query": query, "sources": rows, "ids": ids, "new_ids": new})
            report["ids"] = list(dict.fromkeys(report["ids"] + ids))
            report["new_ids"] = list(dict.fromkeys(report["new_ids"] + new))
    report["history_id"] = store.save_history(criteria, report)
    return report


def verify_one(store, config, record):
    from .model import author_key, title_key
    doi = record["doi"]
    if not doi:
        return "缺少 DOI，未发起核验。"
    pid = record["id"]
    try:
        with API(config) as api:
            verified = api.verify(doi)
        if verified["doi"] != doi:
            store.set_verification(pid, "mismatch", "Crossref 返回 DOI 与请求 DOI 不一致。")
            return "Crossref 返回了不同的 DOI。"
        if not verified["title"]:
            raise APIError("Crossref 未返回可比较的标题。")
        before = store.observations(pid)
        store.ingest([verified])
        notes = "Crossref DOI 端点已返回该记录；已与检索来源比较。"
        same = any(
            title_key(p["title"]) == title_key(verified["title"])
            and p["year"] is not None and p["year"] == verified["year"]
            and p["authors"] and verified["authors"]
            and author_key(p["authors"][0]) == author_key(verified["authors"][0])
            for p in before
        )
        store.set_verification(pid, "confirmed" if same else "", notes)
        return notes
    except (APIError, KeyError, TypeError, ValueError) as e:
        notes = str(e) if isinstance(e, APIError) else f"Crossref 核验响应异常（{type(e).__name__}）"
        if notes.endswith("HTTP 404"):
            notes += "：Crossref 未收录此 DOI；它可能由其他注册机构管理。"
        store.set_verification(pid, "error", notes)
        return notes

