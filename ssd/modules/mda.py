"""MDAWiki (mda.wiki.br), a wiki dos Desbravadores e Aventureiros, dentro do S.S.D.
Com internet, as páginas vêm do site. Cada página aberta aqui fica guardada (texto e imagens) para ler depois
sem internet, com busca. Só são guardadas as páginas que você abre (e, se pedir, as ligadas a uma página,
no máximo LINKED_MAX): o pacote completo das especialidades é vendido pelo próprio MDAWiki (assinatura Plus)."""
import json
import logging
import re
import time
import urllib.parse
from html.parser import HTMLParser

from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

from .. import config, db, net, tasks

log = logging.getLogger("ssd.mda")
API = "https://api.mda.wiki.br/v1"
SITE = "https://mda.wiki.br"
MEDIA_HOST = "https://api.mda.wiki.br/media/"
DIR = config.DATA / "mda"
MEDIA = DIR / "media"
LINKED_MAX = 30          # "salvar as páginas ligadas": no máximo isso por vez
MEDIA_MAX = 5 << 20      # imagens maiores que 5 MB não são guardadas
_con = None


def con():
    global _con
    if _con is None:
        MEDIA.mkdir(parents=True, exist_ok=True)
        _con = db.connect(DIR / "mda.db")
        _con.isolation_level = None
        _con.executescript("""
        CREATE TABLE IF NOT EXISTS pages(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, title TEXT, html TEXT, text TEXT,
                                         meta TEXT, saved REAL, updated TEXT);
        CREATE TABLE IF NOT EXISTS aliases(slug TEXT PRIMARY KEY, target TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(title, text, content='pages', content_rowid='id',
                                                                tokenize='unicode61 remove_diacritics 2');
        CREATE TRIGGER IF NOT EXISTS pages_ai AFTER INSERT ON pages BEGIN
          INSERT INTO pages_fts(rowid, title, text) VALUES (new.id, new.title, new.text); END;
        CREATE TRIGGER IF NOT EXISTS pages_ad AFTER DELETE ON pages BEGIN
          INSERT INTO pages_fts(pages_fts, rowid, title, text) VALUES('delete', old.id, old.title, old.text); END;
        CREATE TRIGGER IF NOT EXISTS pages_au AFTER UPDATE ON pages BEGIN
          INSERT INTO pages_fts(pages_fts, rowid, title, text) VALUES('delete', old.id, old.title, old.text);
          INSERT INTO pages_fts(rowid, title, text) VALUES (new.id, new.title, new.text); END;
        """)
    return _con


# ---------- limpeza do HTML (o conteúdo vem de fora: nada de scripts) ----------
ALLOWED = {"p", "br", "hr", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "dl", "dt", "dd", "b", "strong", "i", "em",
           "u", "s", "small", "sub", "sup", "mark", "blockquote", "pre", "code", "table", "thead", "tbody", "tfoot", "tr",
           "td", "th", "caption", "a", "img", "figure", "figcaption", "span", "div", "abbr", "cite", "q"}
VOID = {"br", "hr", "img"}
DROP_WITH_CONTENT = {"script", "style", "template", "iframe", "object", "embed", "noscript", "svg", "math", "form", "button", "select", "textarea"}
ATTRS = {"a": {"href", "title"}, "img": {"src", "alt", "width", "height", "title"}, "td": {"colspan", "rowspan"},
         "th": {"colspan", "rowspan"}, "ol": {"type", "start"}, "li": {"value"}}


def page_slug(href):
    """Endereço de uma página do MDAWiki -> nome da página (None se for outra coisa)."""
    u = urllib.parse.urlparse(href)
    if u.scheme and u.netloc not in ("mda.wiki.br", "www.mda.wiki.br"):
        return None
    if not u.scheme and not href.startswith("/"):
        return None
    path = urllib.parse.unquote(u.path).strip("/")
    if not path or "/" in path or path.startswith(("p/", "i/", "u/", "l/", "a/", "d/")):
        return None
    return path


class _Clean(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.images, self.links, self.text = [], 0, [], [], []

    def handle_starttag(self, tag, attrs):
        if tag in DROP_WITH_CONTENT:
            self.skip += 1; return
        if self.skip or tag not in ALLOWED:
            return
        keep = []
        for k, v in attrs:
            if k not in ATTRS.get(tag, ()) or v is None:
                continue
            if tag == "a" and k == "href":
                slug = urllib.parse.unquote(v[6:]) if v.startswith("#/mda/") else page_slug(v)   # 1º caso: cópia de outra estação
                if slug:
                    self.links.append(slug); keep.append(("href", "#/mda/" + urllib.parse.quote(slug)))
                    keep.append(("data-slug", slug)); continue
                if not v.lower().startswith(("http://", "https://")):
                    continue
                if v.startswith("/"):
                    v = SITE + v
                keep += [("href", v), ("target", "_blank"), ("rel", "noopener")]; continue
            if tag == "img" and k == "src" and v.startswith("/api/mda/media/"):   # cópia de outra estação
                if not re.fullmatch(r"[\w.-]{1,200}", v[15:]):
                    continue
                keep.append((k, v)); continue
            if tag == "img" and k == "src":
                if not v.startswith(MEDIA_HOST):
                    continue
                name = v[len(MEDIA_HOST):].replace("/", "_")
                if not re.fullmatch(r"[\w.-]{1,200}", name):
                    continue
                self.images.append((v, name)); v = "/api/mda/media/" + name
            keep.append((k, v))
        if tag == "img":
            keep.append(("loading", "lazy"))
        a = "".join(f' {k}="{_esc(v)}"' for k, v in keep)
        self.out.append(f"<{tag}{a}>")

    def handle_endtag(self, tag):
        if tag in DROP_WITH_CONTENT:
            self.skip = max(0, self.skip - 1); return
        if self.skip or tag not in ALLOWED or tag in VOID:
            return
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(_esc(data, quote=False)); self.text.append(data)


def _esc(s, quote=True):
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return s.replace('"', "&quot;") if quote else s


def clean(html):
    p = _Clean(); p.feed(html or ""); p.close()
    return "".join(p.out), p.images, list(dict.fromkeys(p.links)), re.sub(r"\s+", " ", " ".join(p.text)).strip()


# ---------- busca no site e cópia local ----------
def _api(path, timeout=10):
    with net.urlopen(API + path, timeout, headers={"Accept": "application/json"}) as r:
        return json.loads(r.read().decode("utf-8"))


def _save_media(images):
    for url, name in images:
        f = MEDIA / name
        if f.exists():
            continue
        try:
            with net.urlopen(url, 20) as r:
                data = r.read(MEDIA_MAX + 1)
            if len(data) <= MEDIA_MAX:
                f.write_bytes(data)
        except OSError as e:
            log.info("MDAWiki: imagem %s não baixou (%s)", name, e)


def fetch_and_save(slug, depth=0):
    """Busca a página no site, guarda e devolve como fica salva. Segue redirecionamentos (até 3)."""
    d = _api("/pages/" + urllib.parse.quote(slug, safe=""))["data"]
    if d.get("redirect_slug") and d["redirect_slug"] != d["slug"] and depth < 3:
        con().execute("INSERT OR REPLACE INTO aliases VALUES(?,?)", (slug, d["redirect_slug"]))
        return fetch_and_save(d["redirect_slug"], depth + 1)
    html, images, links, text = clean(d.get("html", ""))
    if d.get("image") and d["image"].startswith(MEDIA_HOST):
        n = d["image"][len(MEDIA_HOST):].replace("/", "_")
        if re.fullmatch(r"[\w.-]{1,200}", n):
            images.append((d["image"], n))
    _save_media(images)
    meta = {k: d.get(k) for k in ("categories", "related_pages", "category_members", "canonical_url", "description")}
    meta["links"] = links
    meta["image"] = "/api/mda/media/" + d["image"][len(MEDIA_HOST):].replace("/", "_") if (d.get("image") or "").startswith(MEDIA_HOST) else None
    if slug != d["slug"]:
        con().execute("INSERT OR REPLACE INTO aliases VALUES(?,?)", (slug, d["slug"]))
    c = con()
    row = c.execute("SELECT id FROM pages WHERE slug=?", (d["slug"],)).fetchone()
    vals = (d["title"], html, text, json.dumps(meta, ensure_ascii=False), time.time(), d.get("updated_at"))
    if row:
        c.execute("UPDATE pages SET title=?, html=?, text=?, meta=?, saved=?, updated=? WHERE id=?", vals + (row["id"],))
    else:
        c.execute("INSERT INTO pages(title,html,text,meta,saved,updated,slug) VALUES(?,?,?,?,?,?,?)", vals + (d["slug"],))
    return local(d["slug"])


def store_copy(r):
    """Guarda uma página vinda de outra estação S.S.D. O HTML passa de novo pela limpeza: não confia na outra ponta."""
    slug = str(r.get("slug") or "")[:300]
    if not slug or "/" in slug:
        return None
    html, _images, links, text = clean(r.get("html") or "")
    try:
        m = json.loads(r.get("meta") or "{}")
    except ValueError:
        m = {}
    meta = {k: m.get(k) for k in ("categories", "related_pages", "category_members", "canonical_url", "description")}
    meta["links"] = links
    img = m.get("image") if isinstance(m.get("image"), str) else None
    meta["image"] = img if img and re.fullmatch(r"/api/mda/media/[\w.-]{1,200}", img) else None
    saved = float(r.get("saved") or time.time())
    c = con()
    row = c.execute("SELECT id, saved FROM pages WHERE slug=?", (slug,)).fetchone()
    vals = (str(r.get("title") or slug)[:300], html, text, json.dumps(meta, ensure_ascii=False), saved, r.get("updated"))
    if row and (row["saved"] or 0) >= saved:
        return slug                          # a nossa é igual ou mais nova
    if row:
        c.execute("UPDATE pages SET title=?, html=?, text=?, meta=?, saved=?, updated=? WHERE id=?", vals + (row["id"],))
    else:
        c.execute("INSERT INTO pages(title,html,text,meta,saved,updated,slug) VALUES(?,?,?,?,?,?,?)", vals + (slug,))
    return slug


def local(slug):
    c = con()
    a = c.execute("SELECT target FROM aliases WHERE slug=?", (slug,)).fetchone()
    r = c.execute("SELECT slug,title,html,meta,saved,updated FROM pages WHERE slug=?", (a["target"] if a else slug,)).fetchone()
    if not r:
        return None
    return {"slug": r["slug"], "title": r["title"], "html": r["html"], **json.loads(r["meta"]), "saved": r["saved"], "updated": r["updated"]}


def _saved_set(slugs):
    if not slugs:
        return set()
    q = ",".join("?" * len(slugs))
    return {r[0] for r in con().execute(f"SELECT slug FROM pages WHERE slug IN ({q})", list(slugs))}


def _page(slug, offline):
    if not offline:
        try:
            return {**fetch_and_save(slug), "source": "online"}
        except Exception as e:  # sem internet, site fora do ar, página inexistente…
            if getattr(e, "code", None) == 404:
                if not local(slug):
                    raise HTTPException(404, "Página não encontrada no MDAWiki")
            else:
                log.info("MDAWiki: usando a cópia salva de %s (%s: %s)", slug, type(e).__name__, e)
    p = local(slug)
    if not p:
        raise HTTPException(503, "Sem internet, e esta página ainda não foi salva neste S.S.D.")
    return {**p, "source": "offline"}


async def page(request):
    slug = request.query_params.get("slug", "").strip()[:200]
    if not slug:
        raise HTTPException(400)
    p = await run_in_threadpool(_page, slug, request.query_params.get("offline") == "1")
    linked = (p.get("links") or []) + [x["slug"] for x in (p.get("related_pages") or [])] + [x["slug"] for x in (p.get("category_members") or [])]
    p["saved_links"] = sorted(_saved_set(set(linked)))
    return JSONResponse(p)


def _search(q, offline):
    if not offline:
        try:
            items = _api("/search?" + urllib.parse.urlencode({"q": q, "limit": 15}), 8)["data"]["items"]
            have = _saved_set({i["slug"] for i in items} | {i["redirect_slug"] for i in items if i.get("redirect_slug")})
            return {"online": True, "items": [{"slug": i.get("redirect_slug") or i["slug"], "title": i.get("redirect_title") or i["title"],
                                               "description": (i.get("description") or "")[:200],
                                               "saved": (i.get("redirect_slug") or i["slug"]) in have} for i in items]}
        except Exception as e:  # noqa
            log.info("MDAWiki: busca offline (%s)", e)
    fq = db.fts_query(q)
    rows = con().execute("SELECT p.slug, p.title, snippet(pages_fts, 1, '', '', ' … ', 24) AS snip FROM pages_fts f "
                         "JOIN pages p ON p.id=f.rowid WHERE pages_fts MATCH ? ORDER BY bm25(pages_fts, 6.0, 1.0) LIMIT 30",
                         (fq,)).fetchall() if fq else []
    return {"online": False, "items": [{"slug": r["slug"], "title": r["title"], "description": r["snip"], "saved": True} for r in rows]}


async def search(request):
    q = request.query_params.get("q", "").strip()[:100]
    if len(q) < 2:
        return JSONResponse({"online": True, "items": []})
    return JSONResponse(await run_in_threadpool(_search, q, request.query_params.get("offline") == "1"))


async def saved(request):
    rows = con().execute("SELECT slug, title, saved, updated, meta, length(html) AS size FROM pages ORDER BY title COLLATE NOCASE").fetchall()
    pages = []
    for r in rows:
        m = json.loads(r["meta"] or "{}")
        pages.append({"slug": r["slug"], "title": r["title"], "saved": r["saved"], "updated": r["updated"],
                      "categories": [c["title"] for c in (m.get("categories") or [])], "description": (m.get("description") or "")[:160]})
    media_mb = sum(f.stat().st_size for f in MEDIA.glob("*")) / 1e6 if MEDIA.exists() else 0
    return JSONResponse({"pages": pages, "media_mb": round(media_mb, 1), "task": tasks.get("mda:linked")})


def _clean_media():
    """Apaga as imagens que nenhuma página salva usa mais."""
    used = set()
    for r in con().execute("SELECT html, meta FROM pages"):
        used |= set(re.findall(r"/api/mda/media/([\w.-]+)", (r["html"] or "") + (r["meta"] or "")))
    for f in MEDIA.glob("*"):
        if f.name not in used:
            f.unlink(missing_ok=True)


async def delete(request):
    b = await request.json()
    slugs = [s for s in (b.get("slugs") or [b.get("slug")]) if isinstance(s, str) and s][:5000]
    for slug in slugs:
        con().execute("DELETE FROM pages WHERE slug=?", (slug,))
        con().execute("DELETE FROM aliases WHERE target=? OR slug=?", (slug, slug))
    await run_in_threadpool(_clean_media)
    return JSONResponse({"ok": True, "deleted": len(slugs)})


# ---------- para o assistente ----------
def _paras(html):
    parts = re.split(r"</(?:p|li|h[1-6]|tr|dd|blockquote)>|<br>", html or "")
    out = [re.sub(r"\s+", " ", __import__("html").unescape(re.sub(r"<[^>]+>", " ", x))).strip() for x in parts]
    return [x for x in out if len(x) > 2]


def article(slug):
    """(título, texto) de uma página salva, para o assistente explicar."""
    p = local(slug)
    if not p:
        return None
    return p["title"], "\n".join(_paras(p["html"]))[:7000]


def search_for_ai(q, n=2, maxlen=1500):
    """Trechos das páginas salvas do MDAWiki relevantes para a pergunta."""
    from .wiki import best_text, keywords
    words = keywords(q)
    # "especialidade" aparece em quase toda página: sozinha, não diz qual buscar
    words = [w for w in words if w not in ("especialidade", "especialidades", "requisitos")] or words
    fq = db.fts_query(" ".join(words))
    if not fq:
        return []
    rows = con().execute("SELECT p.slug, p.title, p.html FROM pages_fts f JOIN pages p ON p.id=f.rowid WHERE pages_fts MATCH ? "
                         "ORDER BY bm25(pages_fts, 6.0, 1.0) LIMIT ?", (fq.replace(" ", " OR "), n)).fetchall()
    out = []
    for r in rows:
        text = best_text(_paras(r["html"]), words, maxlen)
        if text:
            out.append({"title": r["title"], "slug": "mda:" + r["slug"], "text": text})
    return out


def _save_linked(progress, slug):
    p = local(slug) or {}
    want = list(dict.fromkeys((p.get("links") or []) + [x["slug"] for x in (p.get("related_pages") or [])]))
    have = _saved_set(set(want))
    todo = [s for s in want if s not in have][:LINKED_MAX]
    ok = 0
    for i, s in enumerate(todo, 1):
        progress(i - 1, len(todo), f"Salvando {i} de {len(todo)}: {s.replace('-', ' ')}")
        try:
            fetch_and_save(s); ok += 1
        except Exception as e:  # noqa
            log.info("MDAWiki: %s não foi salva (%s)", s, e)
        time.sleep(1)  # uma página por segundo: sem sobrecarregar o site
    progress(len(todo), len(todo), f"{ok} páginas salvas" if todo else "As páginas ligadas já estavam salvas")


async def save_linked(request):
    slug = (await request.json()).get("slug", "")
    if not local(slug):
        raise HTTPException(404)
    return JSONResponse({"started": tasks.start("mda:linked", _save_linked, slug)})


async def media(request):
    name = request.path_params["name"]
    f = MEDIA / name
    if not re.fullmatch(r"[\w.-]{1,200}", name) or not f.exists():
        raise HTTPException(404)
    # imagens vêm de fora: um SVG aberto direto não pode rodar script no endereço do S.S.D.
    return FileResponse(f, headers={"Cache-Control": "max-age=604800", "X-Content-Type-Options": "nosniff",
                                    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"})


def info():
    try:
        n = con().execute("SELECT COUNT(*) FROM pages").fetchone()[0]
    except Exception:
        n = 0
    return {"state": "ready" if n else "empty", "count": n}


def routes():
    return [Route("/page", page), Route("/search", search), Route("/saved", saved),
            Route("/delete", delete, methods=["POST"]), Route("/save-linked", save_linked, methods=["POST"]),
            Route("/media/{name}", media)]
