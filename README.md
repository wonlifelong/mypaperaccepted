# mypaperaccepted

**Find papers, refine your question, and follow the evidence.**

[![Open web app](https://img.shields.io/badge/Open-Web%20App-2563EB?style=for-the-badge)](https://wonlifelong.github.io/mypaperaccepted/)

A lightweight bilingual literature discovery tool for researchers. Search across public scholarly indexes using Chinese or English, refine queries, and jump directly to the source records.

## What you can do

- Search PubMed, OpenAlex, Crossref and Europe PMC from the public web app.
- Expand Chinese topics into editable English terms for bilingual discovery.
- Prioritize title relevance, narrow by year, and select a source for advanced queries.
- Open the original bibliographic records and reuse results in your research workflow.

## Workflow preview

![Search interface](docs/previews/search.png)

*Actual local capture of the public search page.*

```text
Research question (中文 or English)
              |
    Edit terms and choose indexes
              |
    Search and rank title matches
              |
    Review papers and open source records
```

[Try the live search interface](https://wonlifelong.github.io/mypaperaccepted/).

## Public web app and self-hosting

The GitHub Pages interface is in `docs/index.html`. A separate Python/Streamlit public entry point is available in `public_app.py`.

```sh
python -m pip install -r requirements-public.txt
python -m streamlit run public_app.py --server.address 127.0.0.1 --server.port 8502
```

Open [the local interface](http://127.0.0.1:8502). On Windows, `start-public.bat` can also launch the app when its environment is prepared.

For server deployment, configure the Streamlit entry point as `public_app.py`. Copy `.env.example` into a private `.env` if needed, configure `OPENALEX_API_KEY` for the Python service and `CONTACT_EMAIL` for polite API requests. Never commit credentials.

```sh
docker build -t mypaperaccepted .
docker run --rm -p 127.0.0.1:8502:8501 mypaperaccepted
```

For a public deployment, configure HTTPS, WebSocket forwarding and request limits. The Python service limits concurrent searches and result counts. External sources may throttle requests. The browser-based app depends on public API availability and does not share a centrally managed quota.

## Data sources

[PubMed](https://pubmed.ncbi.nlm.nih.gov/) · [OpenAlex](https://openalex.org/) · [Crossref](https://www.crossref.org/) · [Europe PMC](https://europepmc.org/)

This independent research tool links to source records. Check original articles, metadata and applicable publisher rights before using material in your work.
