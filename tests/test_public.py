import re
import runpy
import sys
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest

from seedlit import sources
from seedlit.exports import make_bib, make_excel
from seedlit.public import search_public
from seedlit.query import contains, parse
from seedlit.sources import API, APIError, BASE, paper


@pytest.mark.parametrize("limit,takes", [(5, [2, 2, 1]), (2, [1, 1])])
def test_fair_cap(monkeypatch, limit, takes):
    calls = []

    def fetch(self, source, node, start, end, kind, take, oa_only):
        calls.append(take)
        ids = ["shared"] + [node[1] + str(i) for i in range(8)]
        return [paper(source, {"id": i, "title": i}) for i in ids], []

    monkeypatch.setattr(API, "fetch", fetch)
    papers, rows = search_public("a\nb\nc", ["OpenAlex"], None, None, "", limit, False)
    assert calls == takes
    assert [len(row["new_ids"]) for row in rows] == takes
    assert len({p["id"] for p in papers}) == limit


def test_redistribute(monkeypatch):
    calls = []

    def fetch(self, source, node, start, end, kind, take, oa_only):
        calls.append(take)
        return [], []

    monkeypatch.setattr(API, "fetch", fetch)
    search_public("a\nb", ["OpenAlex"], None, None, "", 6, False)
    assert calls == [3, 6]


def test_grammar():
    assert parse('a and "or not" or not b') == parse('a AND "or not" OR NOT b')
    assert parse("candy") == ("plain", "candy")
    assert contains("solid-state", "solid state")
    assert contains("solid state", "solid-state")
    assert not contains("solid states", "solid-state")


@pytest.mark.parametrize("source", ["Crossref", "OpenAlex"])
def test_missing_abstract(monkeypatch, source):
    items = []
    for i, title in enumerate(["Other", "blocked", "", "Mismatch"]):
        if source == "OpenAlex":
            item = dict(id=str(i), title=title, abstract_inverted_index={"other": [0]} if i == 3 else {})
        else:
            item = dict(DOI=f"10.1234/{i}", title=[title], abstract="other" if i == 3 else "")
        items.append(item)
    with API({}) as api:
        monkeypatch.setattr(api, "pages", lambda *args: [(items, 4)])
        records, _ = api.fetch(source, parse("seed and not blocked"), None, None, "", 10)
        assert [p["title"] for p in records] == ["Other"]
        if source == "Crossref":
            assert not api.fetch(source, parse("not blocked"), None, None, "", 10)[0]


@pytest.mark.parametrize("kind,expected", [("conference", "type_crossref:proceedings-article"),
                                          ("review", "type:review")])
def test_openalex_filters(monkeypatch, kind, expected):
    def get(source, url, params):
        assert expected in params["filter"].split(",")
        assert "is_oa:true" in params["filter"]
        return {"meta": {"count": 0}, "results": []}

    with API({}) as api:
        monkeypatch.setattr(api, "get", get)
        assert list(api.pages("OpenAlex", "x", parse("x"), 2020, None, kind, 5, True))


@pytest.mark.parametrize("status", [429, 503])
def test_throttle(monkeypatch, status):
    src = "Crossref"
    waits = []
    monkeypatch.setitem(sources._READY, src, 11)
    monkeypatch.setattr(sources.time, "monotonic", lambda: 10)

    def sleep(delay):
        assert not sources._LOCKS[src].locked()
        waits.append(delay)

    def get(*args, **kwargs):
        assert not sources._LOCKS[src].locked()
        assert kwargs["follow_redirects"]
        assert sources._READY[src] >= 12
        if len(waits) == 1:
            return httpx.Response(status, headers={"Retry-After": "4"})
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(sources.time, "sleep", sleep)
    with API({"HTTP_RETRIES": "1"}) as api:
        monkeypatch.setattr(api.client, "get", get)
        assert api.get(src, BASE[src], {})["ok"]
    assert waits == [1, 4]


@pytest.mark.parametrize("target", ["/new", "https://example.org", "http://api.openalex.org"])
def test_redirect(monkeypatch, target):
    def handler(request):
        assert request.url.host == "api.openalex.org" and request.url.scheme == "https"
        if request.url.path == "/works":
            return httpx.Response(302, headers={"Location": target})
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setitem(sources._READY, "OpenAlex", 0)
    with API({}) as api:
        api.client.close()
        api.client = httpx.Client(transport=httpx.MockTransport(handler), event_hooks=api.client.event_hooks)
        if target == "/new":
            assert api.get("OpenAlex", BASE["OpenAlex"], {})["ok"]
        else:
            with pytest.raises(APIError):
                api.get("OpenAlex", BASE["OpenAlex"], {})


def test_keys():
    p = dict(id=1, authors=["Smith, Jane"], year=2024, doi="10.1234/A", title="Test",
             type="article", journal="", url="", abstract="", keywords=[])

    def keys(*papers):
        return re.findall(r"@article\{([^,]+),", make_bib(papers).decode())

    key = keys(p)[0]
    assert re.fullmatch("smith2024[a-f0-9]{6}", key)
    assert keys(dict(p, id=2, authors=["Jane Smith"], doi="https://doi.org/10.1234/a")) == [key]
    assert keys(dict(p, authors=["张三"]))[0].startswith("zhang2024")
    assert len(set(keys(p, p, dict(p, doi=""), dict(p, doi="", title="New")))) == 4
    assert keys(dict(p, authors=[], year=None))[0].startswith("anonnd")


def test_excel():
    with pytest.raises(NotImplementedError, match="公用版"):
        make_excel([], None, None)


def test_navigation(monkeypatch):
    st = MagicMock()
    st.session_state = {}
    monkeypatch.setitem(sys.modules, "streamlit", st)
    st.segmented_control.return_value = "关于、版权与教程"
    runpy.run_path(str(Path(__file__).parents[1] / "public_app.py"))
    options = st.segmented_control.call_args.kwargs
    for selection in ["文献检索", "关于、版权与教程", "文献检索"]:
        for value in [selection, None]:
            st.session_state[options["key"]] = value
            options["on_change"]()
            assert st.session_state[options["key"]] == selection
