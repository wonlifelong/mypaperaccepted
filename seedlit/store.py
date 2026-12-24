"""Local SQLite database. Source facts and researcher annotations are separate."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import classify, default_profile, validate_profile
from .model import fingerprint, json_winner

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
 id INTEGER PRIMARY KEY, doi TEXT NOT NULL DEFAULT '', fingerprint TEXT NOT NULL DEFAULT '',
 metadata TEXT NOT NULL DEFAULT '{}', lookup TEXT NOT NULL DEFAULT '', lookup_note TEXT NOT NULL DEFAULT '',
 favorite INTEGER NOT NULL DEFAULT 0, manual_grade TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS paper_doi ON papers(doi) WHERE doi <> '';
CREATE INDEX IF NOT EXISTS paper_fp ON papers(fingerprint) WHERE fingerprint <> '';
CREATE TABLE IF NOT EXISTS observations (
 paper_id INTEGER NOT NULL REFERENCES papers(id), source TEXT NOT NULL, source_id TEXT NOT NULL,
 payload TEXT NOT NULL, PRIMARY KEY(source, source_id)
);
CREATE INDEX IF NOT EXISTS obs_paper ON observations(paper_id);
CREATE TABLE IF NOT EXISTS fulltexts (
 paper_id INTEGER PRIMARY KEY REFERENCES papers(id), filename TEXT NOT NULL, origin TEXT NOT NULL,
 checksum TEXT NOT NULL, pdf BLOB NOT NULL, pages TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS extraction (
 paper_id INTEGER NOT NULL REFERENCES papers(id), profile TEXT NOT NULL, field TEXT NOT NULL,
 payload TEXT NOT NULL, PRIMARY KEY(paper_id, profile, field)
);
CREATE TABLE IF NOT EXISTS requests (
 id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, criteria TEXT NOT NULL, report TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS profiles (name TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path):
        self.path = Path(path) if path is not None else None
        self._memory = sqlite3.connect(":memory:") if self.path is None else None
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            p = default_profile()
            c.execute("INSERT OR IGNORE INTO profiles VALUES (?,?)", (p["name"], dumps(p)))

    def close(self):
        if self._memory is not None:
            self._memory.close()

    @contextmanager
    def connect(self):
        c = self._memory or sqlite3.connect(self.path, timeout=20)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            if self._memory is None:
                c.close()

    @staticmethod
    def _observations(c, pid):
        return [json.loads(r[0]) for r in c.execute(
            "SELECT payload FROM observations WHERE paper_id=? ORDER BY source, source_id", (pid,)
        )]

    def _rebuild(self, c, pid):
        row = c.execute("SELECT doi,fingerprint,lookup FROM papers WHERE id=?", (pid,)).fetchone()
        items = self._observations(c, pid)
        result = json_winner(items, row["lookup"])
        stable_doi = row["doi"] or result["doi"]
        result["doi"] = stable_doi
        stable_fp = row["fingerprint"] or fingerprint(result)
        c.execute("UPDATE papers SET metadata=?,doi=?,fingerprint=? WHERE id=?",
                  (dumps(result), stable_doi, stable_fp, pid))

    def ingest(self, records, cap=None, retained=()):
        """Admit up to cap distinct IDs; keep merging observations of admitted IDs."""
        selected, added, admitted = [], [], set(retained)
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            for p in records:
                doi, fp = p["doi"], fingerprint(p)
                src = (p["source"], p["source_id"])
                obs = c.execute("SELECT paper_id FROM observations WHERE source=? AND source_id=?", src).fetchone()
                exact = c.execute("SELECT id FROM papers WHERE doi=?", (doi,)).fetchone() if doi else None
                row = exact or obs
                if row is None and fp:
                    candidates = c.execute(
                        "SELECT id,doi FROM papers WHERE fingerprint=? ORDER BY id", (fp,)
                    ).fetchall()
                    if len(candidates) == 1 and (not doi or not candidates[0]["doi"]):
                        row = candidates[0]
                pid = row[0] if row else None
                if cap is not None and len(admitted) >= cap and pid not in admitted:
                    continue
                if obs and exact and obs[0] != exact[0]:
                    other = c.execute("SELECT doi FROM papers WHERE id=?", (obs[0],)).fetchone()[0]
                    if other:
                        # Provider ID changed DOI; preserve the two DOI records and flag the discrepancy.
                        for key in (obs[0], exact[0]):
                            c.execute("UPDATE papers SET lookup='mismatch', lookup_note=? WHERE id=?",
                                      ("同一来源标识关联到两个 DOI。", key))
                            self._rebuild(c, key)
                        continue
                    # Preserve user-owned state and migrate source rows into the canonical DOI record.
                    self._combine(c, exact[0], obs[0])
                    admitted.discard(obs[0])
                    pid = exact[0]
                    selected = list(dict.fromkeys(pid if i == obs[0] else i for i in selected))
                    added = list(dict.fromkeys(pid if i == obs[0] else i for i in added))
                if pid is None:
                    pid = c.execute("INSERT INTO papers(doi,fingerprint) VALUES(?,?)", (doi, fp)).lastrowid
                    added.append(pid)
                admitted.add(pid)
                saved = p
                prior = c.execute("SELECT payload FROM observations WHERE source=? AND source_id=?", src).fetchone()
                if prior:
                    old = json.loads(prior[0])
                    stable = c.execute("SELECT doi FROM papers WHERE id=?", (pid,)).fetchone()[0]
                    if doi and stable and doi != stable:
                        c.execute("UPDATE papers SET lookup='mismatch', lookup_note=? WHERE id=?",
                                  ("来源更新提供了不同的 DOI。", pid))
                        self._rebuild(c, pid)
                        if pid not in selected:
                            selected.append(pid)
                        continue
                    saved = {k: v or old.get(k, v) for k, v in p.items()}
                c.execute("INSERT INTO observations VALUES (?,?,?,?) ON CONFLICT(source,source_id) DO UPDATE SET payload=excluded.payload,paper_id=excluded.paper_id",
                          (pid, *src, dumps(saved)))
                self._rebuild(c, pid)
                if pid not in selected:
                    selected.append(pid)
        return selected, added

    def _combine(self, c, dest, old):
        c.execute("UPDATE observations SET paper_id=? WHERE paper_id=?", (dest, old))
        a, b = [c.execute("SELECT favorite,manual_grade,note FROM papers WHERE id=?", (i,)).fetchone() for i in (dest, old)]
        c.execute("UPDATE papers SET favorite=?,manual_grade=?,note=? WHERE id=?",
                  (max(a[0], b[0]), a[1] or b[1], "\n".join(dict.fromkeys(x for x in (a[2], b[2]) if x)), dest))
        c.execute("UPDATE OR IGNORE fulltexts SET paper_id=? WHERE paper_id=?", (dest, old))
        c.execute("UPDATE OR IGNORE extraction SET paper_id=? WHERE paper_id=?", (dest, old))
        # If both records carry distinct user documents, retain both rows and expose conflict.
        if c.execute("SELECT 1 FROM fulltexts WHERE paper_id=?", (old,)).fetchone() or c.execute(
            "SELECT 1 FROM extraction WHERE paper_id=?", (old,)
        ).fetchone():
            # This row remains visible so no documents or reviews are deleted.
            c.execute("UPDATE papers SET lookup='mismatch', lookup_note=? WHERE id=?",
                      ("合并 DOI 时保留了另一份本地全文或审核记录。", old))
        else:
            for row in c.execute("SELECT id,report FROM requests").fetchall():
                report = json.loads(row["report"])
                changed = False
                for block in [report, *report.get("queries", [])]:
                    for key in ("ids", "new_ids"):
                        if old in block.get(key, []):
                            block[key] = list(dict.fromkeys(dest if x == old else x for x in block[key]))
                            changed = True
                if changed:
                    c.execute("UPDATE requests SET report=? WHERE id=?", (dumps(report), row["id"]))
            c.execute("DELETE FROM papers WHERE id=?", (old,))

    def get_papers(self, profile, ids=None, favorite=False):
        if ids is not None and not ids:
            return []
        with self.connect() as c:
            q = """SELECT p.*,f.filename,f.origin,f.checksum FROM papers p
                   LEFT JOIN fulltexts f ON f.paper_id=p.id WHERE 1=1"""
            args = []
            if favorite:
                q += " AND p.favorite=1"
            if ids is not None:
                q += " AND p.id IN (SELECT value FROM json_each(?))"
                args.append(dumps(ids))
            rows = c.execute(q + " ORDER BY p.id DESC", args).fetchall()
        result = []
        for row in rows:
            p = json.loads(row["metadata"])
            p.update({k: row[k] for k in ("id", "favorite", "manual_grade", "note", "filename", "origin", "checksum", "lookup_note")})
            auto, reason, species = classify(p, profile)
            p.update(auto_grade=auto, grade=row["manual_grade"] or auto, reason=reason, species=species)
            result.append(p)
        if ids is not None:
            by_id = {p["id"]: p for p in result}
            return [by_id[i] for i in ids if i in by_id]
        return result

    def observations(self, pid):
        with self.connect() as c:
            return self._observations(c, pid)

    def annotate(self, ids, **changes):
        allowed = {"favorite", "manual_grade", "note"}
        if changes and set(changes) <= allowed:
            stmt = ",".join(f"{k}=?" for k in changes)
            with self.connect() as c:
                c.executemany("UPDATE papers SET " + stmt + " WHERE id=?",
                              [(*changes.values(), i) for i in ids])

    def set_verification(self, pid, lookup, note):
        with self.connect() as c:
            c.execute("UPDATE papers SET lookup=?,lookup_note=? WHERE id=?", (lookup, note, pid))
            self._rebuild(c, pid)

    def get_fulltext(self, pid, include_pdf=True):
        with self.connect() as c:
            q = "SELECT * FROM fulltexts WHERE paper_id=?" if include_pdf else (
                "SELECT filename,origin,checksum,pages,created_at FROM fulltexts WHERE paper_id=?")
            r = c.execute(q, (pid,)).fetchone()
            return dict(r) if r else None

    def put_fulltext(self, pid, filename, origin, data, pages):
        sha = hashlib.sha256(data).hexdigest()
        with self.connect() as c:
            c.execute("INSERT OR REPLACE INTO fulltexts VALUES(?,?,?,?,?,?,?)",
                      (pid, filename, origin, sha, data, dumps(pages), now()))
        return sha

    def fields(self, pid, profile):
        with self.connect() as c:
            return {r["field"]: json.loads(r["payload"]) for r in c.execute(
                "SELECT field,payload FROM extraction WHERE paper_id=? AND profile=?", (pid, profile)
            )}

    def put_fields(self, pid, profile, fields):
        with self.connect() as c:
            c.executemany("INSERT OR REPLACE INTO extraction VALUES(?,?,?,?)",
                          [(pid, profile, key, dumps(val)) for key, val in fields.items()])

    def save_history(self, criteria, report):
        with self.connect() as c:
            return c.execute("INSERT INTO requests(created_at,criteria,report) VALUES(?,?,?)",
                             (now(), dumps(criteria), dumps(report))).lastrowid

    def history(self, limit=100):
        with self.connect() as c:
            return [dict(id=r["id"], created_at=r["created_at"], criteria=json.loads(r["criteria"]),
                         report=json.loads(r["report"])) for r in c.execute(
                "SELECT * FROM requests ORDER BY id DESC LIMIT ?", (limit,)
            )]

    def profiles(self):
        with self.connect() as c:
            return {r["name"]: json.loads(r["payload"]) for r in c.execute("SELECT * FROM profiles ORDER BY name")}

    def put_profile(self, profile):
        validate_profile(profile)
        with self.connect() as c:
            c.execute("INSERT OR REPLACE INTO profiles VALUES (?,?)", (profile["name"], dumps(profile)))

    def preference(self, key, default=""):
        with self.connect() as c:
            r = c.execute("SELECT value FROM preferences WHERE key=?", (key,)).fetchone()
            return r[0] if r else default

    def prefer(self, key, value):
        with self.connect() as c:
            c.execute("INSERT OR REPLACE INTO preferences VALUES(?,?)", (key, value))

