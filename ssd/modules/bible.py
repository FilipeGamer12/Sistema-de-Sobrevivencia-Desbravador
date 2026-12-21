"""Bíblia offline em SQLite. Instala traduções sob demanda (download único)."""
import io
import json
import re
import tarfile
import unicodedata
import urllib.request

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .. import config, db, net, tasks
from . import dore

# (código UBS, nome, abreviação)
BOOKS = [
 ("GEN","Gênesis","Gn"),("EXO","Êxodo","Ex"),("LEV","Levítico","Lv"),("NUM","Números","Nm"),("DEU","Deuteronômio","Dt"),
 ("JOS","Josué","Js"),("JDG","Juízes","Jz"),("RUT","Rute","Rt"),("1SA","1 Samuel","1Sm"),("2SA","2 Samuel","2Sm"),
 ("1KI","1 Reis","1Rs"),("2KI","2 Reis","2Rs"),("1CH","1 Crônicas","1Cr"),("2CH","2 Crônicas","2Cr"),("EZR","Esdras","Ed"),
 ("NEH","Neemias","Ne"),("EST","Ester","Et"),("JOB","Jó","Jó"),("PSA","Salmos","Sl"),("PRO","Provérbios","Pv"),
 ("ECC","Eclesiastes","Ec"),("SNG","Cantares de Salomão","Ct"),("ISA","Isaías","Is"),("JER","Jeremias","Jr"),("LAM","Lamentações","Lm"),
 ("EZK","Ezequiel","Ez"),("DAN","Daniel","Dn"),("HOS","Oseias","Os"),("JOL","Joel","Jl"),("AMO","Amós","Am"),
 ("OBA","Obadias","Ob"),("JON","Jonas","Jn"),("MIC","Miqueias","Mq"),("NAM","Naum","Na"),("HAB","Habacuque","Hc"),
 ("ZEP","Sofonias","Sf"),("HAG","Ageu","Ag"),("ZEC","Zacarias","Zc"),("MAL","Malaquias","Ml"),
 ("MAT","Mateus","Mt"),("MRK","Marcos","Mc"),("LUK","Lucas","Lc"),("JHN","João","Jo"),("ACT","Atos","At"),
 ("ROM","Romanos","Rm"),("1CO","1 Coríntios","1Co"),("2CO","2 Coríntios","2Co"),("GAL","Gálatas","Gl"),("EPH","Efésios","Ef"),
 ("PHP","Filipenses","Fp"),("COL","Colossenses","Cl"),("1TH","1 Tessalonicenses","1Ts"),("2TH","2 Tessalonicenses","2Ts"),
 ("1TI","1 Timóteo","1Tm"),("2TI","2 Timóteo","2Tm"),("TIT","Tito","Tt"),("PHM","Filemom","Fm"),("HEB","Hebreus","Hb"),
 ("JAS","Tiago","Tg"),("1PE","1 Pedro","1Pe"),("2PE","2 Pedro","2Pe"),("1JN","1 João","1Jo"),("2JN","2 João","2Jo"),
 ("3JN","3 João","3Jo"),("JUD","Judas","Jd"),("REV","Apocalipse","Ap"),
]
UBS = {b[0]: i for i, b in enumerate(BOOKS, 1)}

SOURCES = {
  "acf": {"name": "Almeida Corrigida Fiel (ACF)", "style": "clássica", "lang": "pt",
          "license": "Verifique a licença da edição (texto da tradução de Almeida)",
          "url": "https://raw.githubusercontent.com/thiagobodruk/biblia/master/json/acf.json"},
  "blivre": {"name": "Bíblia Livre (BLIVRE)", "style": "atual", "lang": "pt",
             "license": "CC BY 3.0 BR — projeto Bíblia Livre",
             "url": "https://github.com/blivre/BibliaLivre/archive/refs/heads/master.tar.gz"},
}

_con = None


def con():
    global _con
    if _con is None:
        _con = db.connect(config.DIRS["bible"] / "bible.db")
        _con.executescript("""
        CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY, name TEXT, style TEXT, license TEXT);
        CREATE TABLE IF NOT EXISTS verses(id INTEGER PRIMARY KEY, version TEXT, book INT, chapter INT, verse INT, text TEXT,
                                          UNIQUE(version, book, chapter, verse));
        CREATE VIRTUAL TABLE IF NOT EXISTS verses_fts USING fts5(text, content='verses', content_rowid='id',
                 tokenize='unicode61 remove_diacritics 2');
        """)
    return _con


# ---------- importadores ----------
def _download(url, progress):
    with net.urlopen(url, timeout=60) as r:
        total = int(r.headers.get("Content-Length") or 0)
        buf, done = io.BytesIO(), 0
        while chunk := r.read(1 << 16):
            buf.write(chunk); done += len(chunk)
            progress(done, total, "Baixando…")
    return buf.getvalue()


def parse_json_bible(data: bytes):
    d = json.loads(data.decode("utf-8-sig"))
    for bi, book in enumerate(d, 1):
        for ci, chap in enumerate(book["chapters"], 1):
            for vi, t in enumerate(chap, 1):
                yield bi, ci, vi, re.sub(r"\s+", " ", t).strip()


def parse_blivre(data: bytes):
    """Formato fonte USFM-like da Bíblia Livre (textos/f4/tr/*.txt)."""
    tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
    for m in tf.getmembers():
        if not (m.isfile() and "/textos/f4/tr/" in m.name and m.name.endswith(".txt")):
            continue
        txt = tf.extractfile(m).read().decode("utf-8-sig")
        code = re.search(r"\\ubs-code\s*\n(\w+)", txt)
        book = UBS.get(code.group(1)) if code else None
        if not book:
            continue
        txt = re.sub(r"\\fn.*?\\\*fn", "", txt, flags=re.S)
        txt = re.sub(r"\\ref.*?\\\*ref", "", txt, flags=re.S)
        txt = re.sub(r"\\psalm-title.*?\\\*psalm-title", "", txt, flags=re.S)
        txt = re.sub(r"\\\*?added", "", txt)
        for part in re.split(r"\\v\s+", txt)[1:]:
            head, _, body = part.partition("\n")
            mm = re.match(r"\S+\.(\d+)\.(\d+)", head.strip())
            if not mm:
                continue
            body = re.sub(r"\\\*?[\w-]+", "", body)
            yield book, int(mm.group(1)), int(mm.group(2)), re.sub(r"\s+", " ", body).strip()


def install(progress, vid):
    src = SOURCES[vid]
    data = _download(src["url"], progress)
    progress(msg="Gravando…")
    rows = list((parse_json_bible if src["url"].endswith(".json") else parse_blivre)(data))
    if len(rows) < 30000:
        raise RuntimeError(f"Texto incompleto ({len(rows)} versículos)")
    c = con()
    c.execute("DELETE FROM verses WHERE version=?", (vid,))
    c.executemany("INSERT INTO verses(version,book,chapter,verse,text) VALUES(?,?,?,?,?)",
                  [(vid, *r) for r in rows])
    c.execute("INSERT OR REPLACE INTO versions VALUES(?,?,?,?)", (vid, src["name"], src["style"], src["license"]))
    c.execute("INSERT INTO verses_fts(verses_fts) VALUES('rebuild')")
    c.commit()
    progress(msg=f"{len(rows)} versículos")


# ---------- referências (ex.: "Jo 3:16") ----------
def _norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(ch for ch in s if unicodedata.category(ch) != "Mn"))


_ALIASES = {}
for i, (_, name, ab) in enumerate(BOOKS, 1):
    for k in (name, ab):
        _ALIASES[k.lower()] = i       # com acento (distingue Jó de João)
        _ALIASES[_norm(k)] = i        # sem acento (João vence Jó em "jo")


def parse_ref(q):
    m = re.match(r"^\s*(\d?\s*[^\d:]+?)\s*(\d+)?(?:\s*[:.,]\s*(\d+)(?:\s*-\s*(\d+))?)?\s*$", q)
    if not m:
        return None
    name = m.group(1).strip()
    book = _ALIASES.get(name.lower()) or _ALIASES.get(_norm(name))
    if not book:
        cands = [i for k, i in _ALIASES.items() if len(_norm(name)) >= 3 and k.startswith(_norm(name))]
        book = cands[0] if len(set(cands)) == 1 else None
    if not book:
        return None
    ch, v1, v2 = (int(x) if x else None for x in m.group(2, 3, 4))
    return book, ch or 1, v1, v2


# ---------- rotas ----------
def _installed():
    return [dict(r) for r in con().execute("SELECT * FROM versions ORDER BY style DESC, name")]


async def versions(request):
    inst = {v["id"]: v for v in _installed()}
    out = [{"id": k, **s, "installed": k in inst} for k, s in SOURCES.items()]
    return JSONResponse({"versions": out, "tasks": {k: tasks.get(f"bible:{k}") for k in SOURCES},
                         "images": {"installed": images_installed(), "total": len(dore.PLATES), "task": tasks.get("bible:images")}})


async def books(request):
    vid = request.query_params.get("version")
    rows = con().execute("SELECT book, MAX(chapter) n FROM verses WHERE version=? GROUP BY book", (vid,)).fetchall()
    n = {r["book"]: r["n"] for r in rows}
    return JSONResponse([{"id": i, "name": b[1], "abbrev": b[2], "chapters": n.get(i, 0),
                          "testament": "AT" if i <= 39 else "NT"} for i, b in enumerate(BOOKS, 1)])


IMG = config.DIRS["bible"] / "images"


def _images(book, chapter):
    return [p for p in dore.BY_CHAPTER.get((book, chapter), []) if (IMG / p["src"]).exists()]


def images_installed():
    return sum((IMG / f"{n:03d}.jpg").exists() for n, *_ in dore.PLATES)


def install_images(progress):
    IMG.mkdir(parents=True, exist_ok=True)
    total = len(dore.PLATES)
    for i, (n, *_r) in enumerate(dore.PLATES, 1):
        dest = IMG / f"{n:03d}.jpg"
        if not dest.exists():
            data = net.get(dore.URL.format(n=n), timeout=60)
            tmp = dest.with_suffix(".part"); tmp.write_bytes(data); tmp.rename(dest)
        progress(i, total, f"Gravura {i} de {total}")


async def chapter(request):
    q = request.query_params
    vid, book, ch = q.get("version"), int(q.get("book", 1)), int(q.get("chapter", 1))
    rows = con().execute("SELECT verse, text FROM verses WHERE version=? AND book=? AND chapter=? ORDER BY verse",
                         (vid, book, ch)).fetchall()
    if not rows:
        raise HTTPException(404)
    return JSONResponse({"book": BOOKS[book - 1][1], "chapter": ch, "verses": [dict(r) for r in rows],
                         "images": _images(book, ch)})


async def compare(request):
    q = request.query_params
    book, ch, v = int(q["book"]), int(q["chapter"]), int(q["verse"])
    rows = con().execute("SELECT version, text FROM verses WHERE book=? AND chapter=? AND verse=?", (book, ch, v)).fetchall()
    return JSONResponse([dict(r) for r in rows])


async def search(request):
    q = request.query_params.get("q", "").strip()
    vid = request.query_params.get("version")
    ref = parse_ref(q)
    if ref and (ref[2] or not re.search(r"\s", q.strip()) or re.search(r"\d", q)):
        book, ch, v1, v2 = ref
        sql, args = "SELECT book,chapter,verse,text FROM verses WHERE version=? AND book=? AND chapter=?", [vid, book, ch]
        if v1:
            sql += " AND verse BETWEEN ? AND ?"; args += [v1, v2 or v1]
        rows = con().execute(sql + " ORDER BY verse LIMIT 200", args).fetchall()
        if rows:
            return JSONResponse({"kind": "ref", "results": [dict(r, ref=_label(r)) for r in rows]})
    fq = db.fts_query(q)
    if not fq:
        return JSONResponse({"kind": "text", "results": []})
    rows = con().execute(
        "SELECT v.book, v.chapter, v.verse, snippet(verses_fts, 0, '<mark>', '</mark>', '…', 24) AS text "
        "FROM verses_fts f JOIN verses v ON v.id=f.rowid WHERE verses_fts MATCH ? AND v.version=? "
        "ORDER BY rank LIMIT 100", (fq, vid)).fetchall()
    return JSONResponse({"kind": "text", "results": [dict(r, ref=_label(r)) for r in rows]})


def _label(r):
    return f"{BOOKS[r['book'] - 1][1]} {r['chapter']}:{r['verse']}"


async def install_route(request):
    vid = (await request.json()).get("id")
    if vid == "images":
        return JSONResponse({"started": tasks.start("bible:images", install_images)})
    if vid not in SOURCES:
        raise HTTPException(400)
    return JSONResponse({"started": tasks.start(f"bible:{vid}", install, vid)})


def info():
    try:
        return {"state": "ready" if _installed() else "empty", "versions": [v["id"] for v in _installed()]}
    except Exception:
        return {"state": "empty"}


def routes():
    IMG.mkdir(parents=True, exist_ok=True)
    return [Route("/versions", versions), Route("/books", books), Route("/chapter", chapter),
            Route("/compare", compare), Route("/search", search),
            Route("/install", install_route, methods=["POST"]), Mount("/img", StaticFiles(directory=IMG))]
