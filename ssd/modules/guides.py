"""Guias em Markdown + busca full-text (SQLite FTS5). Fontes: pacote + ~/.local/share/ssd/guides."""
import hashlib
import pathlib
import re
import shutil
import subprocess
import urllib.parse

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .. import config, db, tasks, vendor

_con = None
CATEGORIES = ["primeiros-socorros", "sobrevivencia", "livro", "outros"]


def _sources():
    for base in (config.PKG / "content" / "guides", config.DIRS["guides"]):
        yield from sorted(base.rglob("*.md"))


def _parse(path):
    text = path.read_text(encoding="utf-8")
    meta, body = {}, text
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1); meta[k.strip()] = v.strip()
        body = m.group(2)
    return meta, body.strip()


def con():
    global _con
    if _con is None:
        _con = db.connect(config.DATA / "guides.db")
        _con.executescript("""
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS guides(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, category TEXT,
                                          title TEXT, ord INTEGER, body TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS guides_fts USING fts5(title, body, content='guides',
                 content_rowid='id', tokenize='unicode61 remove_diacritics 2');
        """)
        cols = {r["name"] for r in _con.execute("PRAGMA table_info(guides)")}
        migrated = "pdf" not in cols
        if migrated:  # bancos antigos: colunas da página original do livro
            _con.execute("ALTER TABLE guides ADD COLUMN pdf TEXT")
            _con.execute("ALTER TABLE guides ADD COLUMN page INTEGER")
        reindex(force=migrated)
    return _con


def reindex(force=False):
    if _con is None:  # abre (e indexa) o banco na primeira vez
        con()
    files = list(_sources())
    sig = hashlib.md5("".join(f"{p}{p.stat().st_mtime_ns}" for p in files).encode()).hexdigest()
    row = _con.execute("SELECT v FROM meta WHERE k='sig'").fetchone()
    if row and row["v"] == sig and not force:
        return
    _con.execute("DELETE FROM guides")
    for p in files:
        meta, body = _parse(p)
        slug = meta.get("slug") or p.stem
        pdf = None
        if meta.get("pdf") and (p.parent / meta["pdf"]).exists():  # página de livro: guarda o PDF original
            try:
                pdf = (p.parent / meta["pdf"]).relative_to(config.DIRS["guides"]).as_posix()
            except ValueError:
                pdf = None
        _con.execute("INSERT OR REPLACE INTO guides(slug,category,title,ord,body,pdf,page) VALUES(?,?,?,?,?,?,?)",
                     (slug, meta.get("category", "outros"), meta.get("title", p.stem),
                      int(meta.get("order", 100)), body, pdf, int(meta["page"]) if pdf and meta.get("page") else None))
    _con.execute("INSERT INTO guides_fts(guides_fts) VALUES('rebuild')")
    _con.execute("INSERT OR REPLACE INTO meta VALUES('sig',?)", (sig,))
    _con.commit()


def search_chunks(q: str, n=3, maxlen=1800):
    """Usado pela IA (RAG): devolve os trechos mais relevantes."""
    from .wiki import keywords  # sem "o que", "como", "é"…: palavras comuns casariam com qualquer guia
    fq = db.fts_query(" ".join(keywords(q)))
    if not fq:
        return []
    rows = con().execute(
        "SELECT g.title, g.slug, g.body FROM guides_fts f JOIN guides g ON g.id=f.rowid "
        "WHERE guides_fts MATCH ? ORDER BY bm25(guides_fts, 5.0, 1.0) LIMIT ?", (fq.replace(" ", " OR "), n)).fetchall()
    words = {w for w in re.findall(r"\w{3,}", _fold(q))}
    return [{"title": r["title"], "slug": r["slug"], "text": _best_sections(r["body"], words, maxlen)} for r in rows]


def _fold(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _best_sections(body, words, maxlen):
    """Guias longos: em vez do começo, junta as seções (##) que mais têm as palavras da pergunta,
    mantendo a ordem original. A introdução (antes da primeira seção) vem junto quando couber."""
    if len(body) <= maxlen:
        return body
    parts = re.split(r"\n(?=#{2,3} )", body)
    folded = [_fold(p) for p in parts]
    stems = [w[:6] for w in words]  # prefixo: "queimadura" acha "queimaduras"
    # palavra que aparece em todas as seções (ex.: "água" no guia de água) vale pouco; a rara decide
    weight = {s: 1 / (1 + sum(s in f for f in folded)) for s in stems}
    sc = {id(p): sum(min(f.count(s), 3) * weight[s] for s in stems) for p, f in zip(parts, folded)}
    score = lambda p: sc[id(p)]
    ranked = sorted(range(len(parts)), key=lambda i: (-score(parts[i]), i))
    keep, size = set(), 0
    for i in ([0] if score(parts[0]) or len(parts[0]) < 400 else []) + ranked:
        if i in keep or size + len(parts[i]) > maxlen:
            continue
        keep.add(i); size += len(parts[i])
    return "\n".join(parts[i] for i in sorted(keep)) or body[:maxlen]


BOOK_PDF = "livro.pdf"


def _page_texts(pdf):
    """Texto de cada página (só para a busca e para o assistente; a leitura mostra a página original)."""
    if shutil.which("pdftotext"):
        out = subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout
        pages = out.split("\f")
        if pages and not pages[-1].strip():
            pages.pop()  # o pdftotext termina com um \f
        return pages
    try:
        from pypdf import PdfReader
    except ImportError:
        from .. import hints
        raise RuntimeError(f"Para ler PDFs, instale: {hints.poppler()}")
    return [(pg.extract_text() or "") for pg in PdfReader(str(pdf)).pages]


def import_pdf(pdf, name, title, move=False):
    """Guarda o PDF e cria um item por página (categoria 'livro'). A interface exibe a própria página do PDF;
    o texto extraído fica só no índice de busca."""
    pages = _page_texts(pdf)
    dest = config.DIRS["guides"] / name
    dest.mkdir(parents=True, exist_ok=True)
    for old in dest.glob("p*.md"):  # reimportação: substitui as páginas antigas
        old.unlink()
    book = dest / BOOK_PDF
    if move:
        shutil.move(str(pdf), book)
    elif pathlib.Path(pdf).resolve() != book.resolve():
        shutil.copyfile(pdf, book)
    for i, page in enumerate(pages, 1):
        (dest / f"p{i:04d}.md").write_text(
            f"---\ntitle: {title} — p. {i}\ncategory: livro\norder: {i}\nslug: {name}-p{i}\n"
            f"pdf: {BOOK_PDF}\npage: {i}\n---\n{page.strip()}\n", encoding="utf-8")
    return len(pages)


_PAGE_SUFFIX = re.compile(r"\s+—\s+p\.\s*\d+$")


def _book_key(r):
    """Páginas do mesmo livro: mesmo PDF (ou, em importações antigas, mesmo prefixo de slug)."""
    return r["pdf"] or re.sub(r"-p\d+$", "", r["slug"])


def units(cat=None):
    """Guias como o usuário os vê: cada guia é um item e cada livro importado é UM item (não uma página por item)."""
    sql, args = "SELECT slug,title,category,pdf,page,ord FROM guides", ()
    if cat:
        sql, args = sql + " WHERE category=?", (cat,)
    out, books = [], {}
    for r in con().execute(sql + " ORDER BY ord, title", args):
        if r["category"] != "livro":
            out.append({"slug": r["slug"], "title": r["title"], "category": r["category"]})
            continue
        b = books.get(_book_key(r))
        if b is None:
            b = books[_book_key(r)] = {"slug": r["slug"], "title": _PAGE_SUFFIX.sub("", r["title"]),
                                       "category": "livro", "book": True, "pages": 0}
            out.append(b)
        b["pages"] += 1
    return out


async def categories(request):
    have = {}
    for u in units():
        have[u["category"]] = have.get(u["category"], 0) + 1
    ordered = [c for c in CATEGORIES if c in have] + [c for c in have if c not in CATEGORIES]
    return JSONResponse([{"id": c, "count": have[c]} for c in ordered])


async def listing(request):
    return JSONResponse(units(request.query_params.get("category")))


def article(slug, maxlen=7000):
    """Texto de um guia (ou de uma página de livro) para o assistente ler antes de conversar."""
    r = con().execute("SELECT title, body FROM guides WHERE slug=?", (slug,)).fetchone()
    return (r["title"], r["body"][:maxlen]) if r else None


async def get(request):
    r = con().execute("SELECT slug,title,category,body,pdf,page FROM guides WHERE slug=?",
                      (request.query_params.get("slug", ""),)).fetchone()
    if not r:
        raise HTTPException(404)
    g = dict(r)
    if g["pdf"]:  # página de livro: a interface mostra a página original do PDF
        near = lambda op, order: con().execute(
            f"SELECT slug FROM guides WHERE pdf=? AND page{op}? ORDER BY page {order} LIMIT 1", (g["pdf"], g["page"])).fetchone()
        prev, nxt = near("<", "DESC"), near(">", "ASC")
        g.update(pdf_url="/api/guides/files/" + urllib.parse.quote(g["pdf"]),
                 prev=prev and prev["slug"], next=nxt and nxt["slug"],
                 pages=con().execute("SELECT MAX(page) FROM guides WHERE pdf=?", (g["pdf"],)).fetchone()[0])
    return JSONResponse(g)


async def viewer_status(request):
    return JSONResponse({"installed": vendor.pdfjs_installed(), "task": tasks.get("vendor:pdfjs")})


async def viewer_install(request):
    return JSONResponse({"started": tasks.start("vendor:pdfjs", lambda progress: vendor.install(progress, parts=("pdfjs",)))})


async def search(request):
    fq = db.fts_query(request.query_params.get("q", ""))
    if not fq:
        return JSONResponse([])
    rows = con().execute(
        "SELECT g.slug, g.title, g.category, snippet(guides_fts, 1, '<mark>', '</mark>', ' … ', 18) AS snip "
        "FROM guides_fts f JOIN guides g ON g.id=f.rowid WHERE guides_fts MATCH ? "
        "ORDER BY bm25(guides_fts, 5.0, 1.0) LIMIT 40", (fq,)).fetchall()
    return JSONResponse([dict(r) for r in rows])


async def upload_pdf(request):
    """Recebe o PDF como corpo bruto (sem dependências de formulário) e importa numa tarefa em segundo plano."""
    # a interface manda o título com encodeURIComponent (cabeçalhos HTTP não aceitam acentos)
    title = urllib.parse.unquote(request.headers.get("x-title", "")).strip()[:80] or "Livro importado"
    name = re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", title.lower())).strip("-")[:40] or "livro"
    dest = config.DIRS["guides"] / f"{name}.upload.pdf"
    with dest.open("wb") as f:
        async for chunk in request.stream():
            f.write(chunk)
    with dest.open("rb") as f:
        ok = f.read(4) == b"%PDF"
    if not ok:
        dest.unlink(); raise HTTPException(400, "O arquivo não é um PDF")

    def job(progress):
        progress(msg="Lendo as páginas…")
        try:
            n = import_pdf(dest, name, title, move=True)
        finally:
            dest.unlink(missing_ok=True)
        reindex(force=True)
        progress(n, n, f"{n} páginas importadas")
    return JSONResponse({"started": tasks.start("guides:import", job)})


async def import_status(request):
    return JSONResponse(tasks.get("guides:import"))


async def reindex_route(request):
    reindex(force=True)
    return JSONResponse({"ok": True})


def info():
    try:
        n = len(units())  # cada livro conta como 1
    except Exception:
        n = 0
    return {"state": "ready", "count": n}


def routes():
    return [Route("/categories", categories), Route("/list", listing), Route("/get", get),
            Route("/search", search), Route("/reindex", reindex_route, methods=["POST"]),
            Route("/import", upload_pdf, methods=["POST"]), Route("/import/status", import_status),
            Route("/viewer", viewer_status), Route("/viewer/install", viewer_install, methods=["POST"]),
            Mount("/files", StaticFiles(directory=config.DIRS["guides"]))]
