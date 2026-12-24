"""Scholarly API adapters. No fabricated fallbacks."""
import html
import re
import threading
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import httpx
from .model import doi_key, safe_url
from .query import crossref_branches, matches, render

SOURCES = ("OpenAlex", "Crossref", "Europe PMC", "Semantic Scholar")
TYPES = {"article": "期刊文章", "review": "综述", "preprint": "预印本", "conference": "会议论文",
         "book": "图书/章节", "thesis": "学位论文", "other": "其他"}
BASE = {"OpenAlex": "https://api.openalex.org/works", "Crossref": "https://api.crossref.org/works",
        "Europe PMC": "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        "Semantic Scholar": "https://api.semanticscholar.org/graph/v1/paper/search/bulk"}

TYPE_MAP = {
    "OpenAlex": {"article": ["article"], "preprint": ["preprint"], "review": ["review"],
                 "conference": ["proceedings-article"], "book": ["book", "book-chapter"], "thesis": ["dissertation"]},
    "Crossref": {"article": ["journal-article"], "preprint": ["posted-content"],
                 "conference": ["proceedings-article"], "book": ["book", "monograph", "book-chapter"],
                 "thesis": ["dissertation"]},
    "Europe PMC": {"article": ["journal article"], "review": ["review", "systematic review", "meta-analysis"],
                   "preprint": ["preprint"], "conference": ["conference paper"], "book": ["book", "book chapter"],
                   "thesis": ["thesis"]},
    "Semantic Scholar": {"article": ["JournalArticle"], "review": ["Review", "MetaAnalysis"], "preprint": [],
                         "conference": ["Conference"], "book": ["Book", "BookSection"], "thesis": []},
}
_LOCKS = {source: threading.Lock() for source in SOURCES}
_READY = dict.fromkeys(SOURCES, 0.0)


class APIError(Exception):
    pass


def clean(v):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", str(v or ""))).split())


def first(v):
    return (v or [""])[0]


def dicts(v):
    return [x for x in (v or []) if isinstance(x, dict)]


def year(v):
    m = re.match(r"^(\d{4})", str(v or ""))
    return int(m[1]) if m else None


def inverted(index):
    return " ".join(word for _, word in sorted(
        (pos, word) for word, positions in (index or {}).items() for pos in positions
    ))


def typed(source, values):
    ls = {str(x).lower() for x in values if x}
    order = ("review", "preprint", "conference", "thesis", "book", "article")
    return next((t for t in order if ls & {s.lower() for s in TYPE_MAP[source].get(t, [])}), "other")


def paper(source, item):
    doi, title, authors, yr, journal, abstract, url, keywords, oa, kind, sid = (
        "", "", [], None, "", "", "", [], "", "other", ""
    )
    oa_reported, oa_url = False, ""
    if source == "OpenAlex":
        loc = item.get("primary_location") or {}
        oa_locations = [item.get("best_oa_location") or {}, *dicts(item.get("locations"))]
        upstream_oa = item.get("open_access") or {}
        oa_reported = upstream_oa.get("is_oa") is True or any(x.get("is_oa") is True for x in oa_locations)
        if oa_reported:
            oa_url = safe_url(upstream_oa.get("oa_url"), https=True) or next((
                safe_url(x.get("landing_page_url"), https=True) for x in oa_locations
                if x.get("is_oa") is True and safe_url(x.get("landing_page_url"), https=True)
            ), "")
        oa = next((safe_url(x.get("pdf_url"), https=True) for x in oa_locations
                   if x.get("is_oa") and safe_url(x.get("pdf_url"), https=True)), "")
        sid = item.get("id")
        title, doi, yr = item.get("title"), item.get("doi"), year(item.get("publication_year"))
        url = loc.get("landing_page_url") or sid
        journal = (loc.get("source") or {}).get("display_name")
        authors = [(a.get("author") or {}).get("display_name") for a in dicts(item.get("authorships"))]
        keywords = [k.get("display_name") for k in dicts(item.get("keywords"))]
        abstract = inverted(item.get("abstract_inverted_index"))
        kind = typed(source, [item.get("type"), item.get("type_crossref")])
    elif source == "Crossref":
        doi = item.get("DOI")
        sid = doi_key(doi)
        title = first(item.get("title"))
        authors = [", ".join(filter(None, (a.get("family"), a.get("given")))) or a.get("name")
                   for a in dicts(item.get("author"))]
        for key in ("published", "issued", "published-print", "published-online"):
            date = first((item.get(key) or {}).get("date-parts"))
            if date and (yr := year(first(date))):
                break
        journal, abstract, url = first(item.get("container-title")), item.get("abstract"), item.get("URL")
        keywords = item.get("subject") or []
        kind = typed(source, [item.get("type")])
    elif source == "Europe PMC":
        src, ident = item.get("source"), item.get("id")
        sid = f"{src}:{ident}" if src and ident else ""
        title, doi, yr, abstract = item.get("title"), item.get("doi"), year(item.get("pubYear")), item.get("abstractText")
        journal = ((item.get("journalInfo") or {}).get("journal") or {}).get("title") or item.get("journalTitle")
        authors = [a.get("fullName") or a.get("collectiveName")
                   for a in dicts((item.get("authorList") or {}).get("author"))]
        keywords = (item.get("keywordList") or {}).get("keyword") or []
        url = f"https://europepmc.org/article/{quote(src, safe='')}/{quote(ident, safe='')}" if sid else ""
        is_oa = item.get("isOpenAccess") == "Y"
        if is_oa:
            oa_reported = True
            oa_url = url
            links = dicts((item.get("fullTextUrlList") or {}).get("fullTextUrl"))
            oa = next((safe_url(x.get("url"), https=True) for x in links
                       if (x.get("documentStyle") or "").lower() == "pdf"
                       and (x.get("availabilityCode") or "").upper() in {"OA", "F"}
                       and safe_url(x.get("url"), https=True)), "")
        kind = typed(source, (item.get("pubTypeList") or {}).get("pubType") or [])
    else:
        sid, title = item.get("paperId"), item.get("title")
        doi = (item.get("externalIds") or {}).get("DOI")
        yr, abstract, url = year(item.get("year")), item.get("abstract"), item.get("url")
        journal = (item.get("journal") or {}).get("name") or item.get("venue")
        authors = [a.get("name") for a in dicts(item.get("authors"))]
        if item.get("isOpenAccess"):
            oa_reported = True
            oa = (item.get("openAccessPdf") or {}).get("url")
        kind = typed(source, item.get("publicationTypes") or [])
    doi = doi_key(doi)
    return dict(source=source, source_id=str(sid or ""), doi=doi, title=clean(title), year=yr,
                authors=[clean(a) for a in authors if clean(a)], journal=clean(journal), abstract=clean(abstract),
                url=safe_url(url) or (f"https://doi.org/{quote(doi, safe='/')}" if doi else ""),
                keywords=list(dict.fromkeys(clean(k) for k in keywords if clean(k))), oa_pdf=safe_url(oa, https=True),
                type=kind, oa_reported=oa_reported, oa_url=oa_url or safe_url(oa, https=True))


def retry_delay(value, attempt):
    if value:
        try:
            return max(2**attempt, float(value))
        except ValueError:
            try:
                return max(2**attempt, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
    return 2**attempt


def _check_destination(request):
    # httpx forwards custom headers such as x-api-key across origins.
    if request.url.scheme != "https" or request.url.port is not None or request.url.host not in API_HOSTS:
        raise APIError("已拒绝不受信任的 API 重定向。")
    if request.url.host != httpx.URL(BASE["Semantic Scholar"]).host:
        request.headers.pop("x-api-key", None)


API_HOSTS = {httpx.URL(url).host for url in BASE.values()}


class API:
    def __init__(self, settings):
        self.config = settings
        self.timeout = float(settings.get("HTTP_TIMEOUT") or 15)
        self.retries = int(settings.get("HTTP_RETRIES") or 3)
        if not 1 <= self.timeout <= 120 or not 0 <= self.retries <= 6:
            raise ValueError("HTTP_TIMEOUT 须在 1–120 秒，HTTP_RETRIES 须在 0–6 次。")
        self.email = (settings.get("CONTACT_EMAIL") or "").strip()
        agent = "SeedLit/1.0"
        if self.email:
            agent += f" (mailto:{self.email})"
        self.client = httpx.Client(timeout=self.timeout, event_hooks={"request": [_check_destination]},
                                   headers={"User-Agent": agent, "Accept": "application/json"})

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.client.close()

    def get(self, source, url, params):
        params = dict(params)
        headers = {}
        if source in {"OpenAlex", "Crossref"} and self.email:
            params["mailto"] = self.email
        if source == "OpenAlex" and self.config.get("OPENALEX_API_KEY"):
            headers["Authorization"] = "Bearer " + self.config["OPENALEX_API_KEY"]
        if source == "Semantic Scholar" and self.config.get("SEMANTIC_SCHOLAR_API_KEY"):
            headers["x-api-key"] = self.config["SEMANTIC_SCHOLAR_API_KEY"]
        gap = {"Crossref": 1.05, "Semantic Scholar": 1.2, "OpenAlex": 0.15, "Europe PMC": 0.25}[source]
        for attempt in range(self.retries + 1):
            try:
                with _LOCKS[source]:
                    slot = max(time.monotonic(), _READY[source])
                    _READY[source] = slot + gap
                time.sleep(max(0, slot - time.monotonic()))
                res = self.client.get(url, params=params, headers=headers, follow_redirects=True)
                if res.status_code == 429 or 500 <= res.status_code < 600:
                    wait = retry_delay(res.headers.get("Retry-After"), attempt)
                    with _LOCKS[source]:
                        _READY[source] = max(_READY[source], time.monotonic() + min(wait, 300))
                    if attempt < self.retries and wait <= 60:
                        continue
            except (httpx.RequestError, httpx.InvalidURL, UnicodeError) as e:
                if attempt < self.retries:
                    time.sleep(2**attempt)
                    continue
                # Never expose request URLs, environment secrets or credentials in logs or UI.
                raise APIError(f"{source} 网络请求失败（{type(e).__name__}）") from None
            if res.status_code != 200:
                raise APIError(f"{source} HTTP {res.status_code}" +
                               ("（请检查配额、API 密钥或稍后重试）" if res.status_code in {401,403,429} else ""))
            try:
                data = res.json()
                if not isinstance(data, dict) or data.get("errCode") or data.get("error"):
                    raise ValueError
                return data
            except ValueError:
                raise APIError(f"{source} 返回了无法解析的 API 响应。") from None

    def verify(self, doi):
        item = self.get("Crossref", BASE["Crossref"] + "/" + quote(doi, safe="/"), {})["message"]
        return paper("Crossref", item)

    def fetch(self, source, node, start, end, kind, take, oa_only=False):
        """Return candidates and factual per-branch statistics even after partial failure."""
        records, stats, seen = [], [], set()
        if source == "Crossref":
            branches = list(dict.fromkeys(" ".join(x) for x in crossref_branches(node)))
        else:
            branches = [render(node, source)]
        for q in branches:
            stat = {"query": q, "hits": None, "fetched": 0, "matched": 0, "pages": 0, "error": ""}
            stats.append(stat)
            if not q:
                stat["error"] = "NOT 分支没有正向候选词；Crossref 不执行无界全库扫描。"
                continue
            try:
                for items, hits in self.pages(source, q, node, start, end, kind, take, oa_only):
                    stat["hits"] = hits if stat["hits"] is None else stat["hits"]
                    stat["fetched"] += len(items)
                    stat["pages"] += 1
                    for item in items:
                        p = paper(source, item)
                        if not p["title"] or not p["source_id"]:
                            continue
                        if oa_only and not p["oa_reported"]:
                            continue
                        if start and (not p["year"] or p["year"] < start):
                            continue
                        if end and (not p["year"] or p["year"] > end):
                            continue
                        if kind and kind != p["type"]:
                            continue
                        if (source == "Crossref" or node[0] != "plain") and not matches(
                            node, [p["title"], p["abstract"], *p["keywords"]],
                            incomplete=source in {"OpenAlex", "Crossref"} and not p["abstract"]
                        ):
                            continue
                        stat["matched"] += 1
                        if p["source_id"] not in seen:
                            records.append(p)
                            seen.add(p["source_id"])
                    if stat["matched"] >= take:
                        break
            except (APIError, KeyError, AttributeError, TypeError, ValueError) as e:
                stat["error"] = str(e) if isinstance(e, APIError) else f"{source} 响应字段异常（{type(e).__name__}）"
        return records, stats

    def pages(self, source, q, node, start, end, kind, take, oa_only=False):
        size = min(100, max(10, take))
        cursor = "*"
        strict = node[0] != "plain"
        # Bound local scans if the provider cannot enforce the requested condition.
        for _ in range(max(3, (take + size - 1) // size + 2)):
            f, options = [], {}
            types = TYPE_MAP[source].get(kind, [])
            if source == "OpenAlex":
                if oa_only:
                    f.append("is_oa:true")
                if start:
                    f.append(f"from_publication_date:{start}-01-01")
                if end:
                    f.append(f"to_publication_date:{end}-12-31")
                if kind == "conference":
                    f.append("type_crossref:proceedings-article")
                elif types:
                    f.append("type:" + "|".join(types))
                # Exact search also covers full text unavailable for local matching.
                options = {"search.exact" if strict else "search": q, "per-page": size, "cursor": cursor}
                if f:
                    options["filter"] = ",".join(f)
            elif source == "Crossref":
                if start:
                    f.append(f"from-pub-date:{start}-01-01")
                if end:
                    f.append(f"until-pub-date:{end}-12-31")
                if len(types) == 1:
                    f.append("type:" + types[0])
                options = {"query.bibliographic": q, "rows": size, "cursor": cursor}
                if f:
                    options["filter"] = ",".join(f)
            elif source == "Europe PMC":
                if oa_only:
                    f.append("OPEN_ACCESS:Y")
                if start or end:
                    f.append(f"FIRST_PDATE:[{start or '0001'}-01-01 TO {end or '9999'}-12-31]")
                if types:
                    f.append("(" + " OR ".join(f'PUB_TYPE:"{t}"' for t in types) + ")")
                options = {"query": " AND ".join([f"({q})", *f]), "pageSize": size, "cursorMark": cursor,
                           "format": "json", "resultType": "core", "synonym": "false"}
            else:
                options = {"query": q, "fields": "title,abstract,year,authors,journal,venue,url,externalIds,publicationTypes,isOpenAccess,openAccessPdf"}
                if cursor != "*":
                    options["token"] = cursor
                if start or end:
                    options["year"] = f"{start or ''}-{end or ''}"
                if types:
                    options["publicationTypes"] = ",".join(types)
            data = self.get(source, BASE[source], options)
            if source == "OpenAlex":
                meta = data["meta"]
                items, hits, next_ = data["results"], meta["count"], meta.get("next_cursor")
            elif source == "Crossref":
                m = data["message"]
                items, hits, next_ = m["items"], m["total-results"], m.get("next-cursor")
            elif source == "Europe PMC":
                items, hits, next_ = data["resultList"]["result"], data["hitCount"], data.get("nextCursorMark")
            else:
                items, hits, next_ = data["data"], data["total"], data.get("token")
            if not isinstance(items, list) or not isinstance(hits, int):
                raise ValueError("Invalid response shape")
            yield items, hits
            if not next_ or next_ == cursor or not items or (source == "Crossref" and len(items) < size):
                break
            cursor = next_

