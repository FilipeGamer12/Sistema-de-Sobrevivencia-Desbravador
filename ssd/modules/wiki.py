"""Wikipédia (e outros conteúdos Kiwix) offline, opcional. Lê arquivos .zim com libzim:
um arquivo único, com busca embutida, sem servidor extra. Catálogo consultado no library.kiwix.org."""
import json
import logging
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from .. import config, net, tasks

log = logging.getLogger("ssd.wiki")
ZIM = config.DATA / "zim"
CATALOG = "https://library.kiwix.org/catalog/v2/entries?lang=por&count=200&q={q}"
_open = {}


def have_libzim():
    try:
        import libzim  # noqa
        return True
    except ImportError:
        return False


def archive(name):
    from libzim.reader import Archive
    if name not in _open:
        f = ZIM / f"{name}.zim"
        if not f.exists():
            raise HTTPException(404)
        _open[name] = Archive(str(f))
    return _open[name]


def installed():
    out = []
    for f in sorted(ZIM.glob("*.zim")):
        title = f.stem
        try:
            title = archive(f.stem).get_metadata("Title").decode()
        except Exception:
            pass
        out.append({"id": f.stem, "title": title, "size_mb": round(f.stat().st_size / 1e6)})
    return out


# ---------- catálogo ----------
def _tag(e):
    return e.tag.rsplit("}", 1)[-1]


def catalog(query="wikipedia"):
    root = ET.fromstring(net.get(CATALOG.format(q=urllib.parse.quote(query)), timeout=30))
    items = []
    for e in root:
        if _tag(e) != "entry":
            continue
        d = {_tag(c): (c.text or "").strip() for c in e}
        for c in e:
            href = c.get("href", "")
            if _tag(c) == "link" and (".zim" in href) and "acquisition" in (c.get("rel") or ""):
                d["url"] = re.sub(r"\.meta4$", "", href)
                d["size_mb"] = round(int(c.get("length") or 0) / 1e6)
        if d.get("url"):
            items.append({"id": d["url"].rsplit("/", 1)[-1][:-4], "title": d.get("title", ""), "summary": d.get("summary", ""),
                          "flavour": d.get("flavour", ""), "articles": d.get("articleCount", ""),
                          "updated": d.get("updated", "")[:10], "url": d["url"], "size_mb": d["size_mb"]})
    return sorted(items, key=lambda x: x["size_mb"])


_cancel = set()


def url_for(zid):
    """Endereço de um pacote pelo nome (para retomar downloads antigos, sem anotação do endereço)."""
    return f"https://download.kiwix.org/zim/{zid.split('_')[0]}/{zid}.zim"


def partials():
    out = []
    for p in sorted(ZIM.glob("*.zim.part")):
        zid = p.name[:-len(".zim.part")]
        meta = _meta(zid)
        out.append({"id": zid, "title": meta.get("title") or zid, "size_mb": round(net.partial_size(p) / 1e6),
                    "total_mb": round((meta.get("total") or net.partial_total(p)) / 1e6) or None})
    return out


def _meta(zid):
    try:
        return json.loads((ZIM / f"{zid}.zim.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def download(progress, url, zid, title=""):
    """Baixa com retomada: se a conexão cair (ou o S.S.D. for fechado), continua de onde parou."""
    ZIM.mkdir(parents=True, exist_ok=True)
    part, final, metaf = ZIM / f"{zid}.zim.part", ZIM / f"{zid}.zim", ZIM / f"{zid}.zim.json"
    meta = {**_meta(zid), "url": url, "id": zid, **({"title": title} if title else {})}
    metaf.write_text(json.dumps(meta), encoding="utf-8")
    _cancel.discard(zid)
    try:  # várias conexões ao mesmo tempo, com retomada (ver net.download)
        net.download(url, final, progress=progress, label="Baixando", cancel=lambda: zid in _cancel)
    except InterruptedError:
        part.unlink(missing_ok=True); net._state_file(part).unlink(missing_ok=True); metaf.unlink(missing_ok=True)
        raise RuntimeError("Download cancelado")
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"O servidor recusou o download (HTTP {e.code})")
    except OSError as e:
        log.warning("Wikipédia: download de %s parou (%s)", zid, e)
        raise RuntimeError(f"A conexão caiu várias vezes ({e}). Clique em Continuar quando a internet voltar.")
    metaf.unlink(missing_ok=True)
    _open.pop(zid, None)
    progress(100, 100, f"Pronto: {final.stat().st_size / 1e6:.0f} MB")


class _Cancelled(Exception):
    pass


def resume_all():
    """Ao iniciar: retoma os downloads que ficaram pela metade."""
    for p in partials():
        if tasks.get(f"zim:{p['id']}").get("state") != "running":
            tasks.start(f"zim:{p['id']}", download, _meta(p["id"]).get("url") or url_for(p["id"]), p["id"])


# ---------- texto para o assistente ----------
from html.parser import HTMLParser  # noqa: E402

_STOP = set("""a o e as os um uma uns umas de da do das dos em na no nas nos por para pra com sem que qual quais quem
como onde quando porque por que se sua seu suas seus meu minha é são ser foi era tem ter há isso isto essa esse
aquele aquela ao aos à às mais menos muito pouco me te lhe nós eles elas ela ele eu você vocês não sim já também
ou mas pelo pela pelos pelas sobre entre até depois antes fazer faz posso pode devo deve explique explica fale
diga quero saber funciona funcionamento significa serve acontece existe""".split())


class _Text(HTMLParser):
    """Tira o texto corrido de um artigo: parágrafos, listas e títulos; ignora menus, tabelas, notas e referências."""
    KEEP, SKIP = {"p", "li", "h1", "h2", "h3", "h4", "dd", "blockquote"}, {"script", "style", "table", "sup", "nav",
                                                                           "footer", "figure", "math", "noscript"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.buf, self.skip, self.depth = [], [], 0, 0

    def handle_starttag(self, tag, attrs):
        cls = dict(attrs).get("class") or ""
        if tag in self.SKIP or "reflist" in cls or "navbox" in cls or "mw-references" in cls:
            self.skip += 1 if tag not in ("br", "img") else 0
        elif tag in self.KEEP:
            self._flush(); self.depth += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.KEEP:
            self._flush(); self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if not self.skip and self.depth:
            self.buf.append(data)

    def _flush(self):
        t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if len(t) > 2:
            self.out.append(t)
        self.buf = []


def article_text(zid, path):
    """(título, parágrafos) de um artigo."""
    a = archive(zid)
    e = a.get_entry_by_path(path)
    if e.is_redirect:
        e = e.get_redirect_entry()
    it = e.get_item()
    if not it.mimetype.startswith("text/html"):
        return e.title, []
    p = _Text()
    p.feed(bytes(it.content).decode("utf-8", "replace"))
    p._flush()
    return e.title, p.out


def _fold(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def best_text(paras, words, maxlen):
    """Começo do artigo (a definição) + os parágrafos com mais palavras da pergunta, na ordem original."""
    if not paras:
        return ""
    stems = [_fold(w)[:6] for w in words]
    score = [sum(_fold(p).count(s) for s in stems) for p in paras]
    keep, size = [], 0
    order = [0] + sorted(range(1, len(paras)), key=lambda i: -score[i])
    for i in order:
        if i and not score[i] and size > maxlen / 2:
            break
        if size + len(paras[i]) > maxlen:
            continue
        keep.append(i); size += len(paras[i])
    return "\n".join(paras[i] for i in sorted(keep))


def keywords(q):
    return [w for w in re.findall(r"\w{2,}", q.lower()) if w not in _STOP][:8]


def search_for_ai(q, n=2, maxlen=1500):
    """Trechos da Wikipédia offline relevantes para a pergunta (usados pelo assistente)."""
    if not have_libzim():
        return []
    words = keywords(q)
    if not words:
        return []
    from libzim.search import Query, Searcher
    from libzim.suggestion import SuggestionSearcher
    fw = {_fold(w)[:6] for w in words}
    hits = []
    for z in installed():
        try:
            a = archive(z["id"])
            cands = []  # (caminho, título, ordem)
            if a.has_fulltext_index:
                for qq in [" ".join(words)] + ([" OR ".join(words)] if len(words) > 1 else []):
                    cands += [(r.path, r.title) for r in Searcher(a).search(Query().set_query(qq)).get_results(0, 6)]
            if a.has_title_index:  # títulos: "eletrólise da água" acha o artigo com esse nome
                for qq in {" ".join(words), " ".join(words[-2:]), words[-1]}:
                    cands += [(r, a.get_entry_by_path(r).title) for r in SuggestionSearcher(a).suggest(qq).get_results(0, 4)]
            seen, ranked = set(), []
            for i, (path, title) in enumerate(cands):
                if path in seen:
                    continue
                seen.add(path)
                tw = {_fold(t)[:6] for t in re.findall(r"\w{3,}", title)}
                ranked.append((-len(fw & tw) + 0.5 * len(tw - fw) / max(1, len(tw)), i, path))
            hits += [(z["id"], p) for *_, p in sorted(ranked)[:n + 2]]
        except Exception:
            log.debug("Wikipédia: busca para o assistente falhou em %s", z["id"], exc_info=True)
    out, titles = [], set()
    for zid, path in hits:
        if len(out) >= n:
            break
        try:
            title, paras = article_text(zid, path)
            text = best_text(paras, words, maxlen)
            if text and title.lower() not in titles:  # dois caminhos que levam ao mesmo artigo
                titles.add(title.lower())
                out.append({"title": title, "slug": f"wiki:{zid}/{path}", "text": text})
        except Exception:
            continue
    return out


def article(ref, maxlen=7000):
    """Artigo inteiro (até maxlen) para a conversa "pedir explicação". ref = "zim/caminho"."""
    zid, _, path = ref.partition("/")
    try:
        title, paras = article_text(zid, path)
    except Exception:
        return None
    text, size = [], 0
    for p in paras:
        if size + len(p) > maxlen:
            break
        text.append(p); size += len(p)
    return (title, "\n".join(text)) if text else None


# ---------- rotas ----------
async def status(request):
    return JSONResponse({"libzim": have_libzim(), "installed": installed(), "partial": partials(),
                         "free_gb": round(shutil.disk_usage(ZIM).free / 1e9, 1),
                         "tasks": {k: v for k, v in tasks.all_tasks().items() if k.startswith("zim:")}})


async def catalog_route(request):
    try:
        return JSONResponse(catalog(request.query_params.get("q", "wikipedia")))
    except Exception as e:
        return JSONResponse({"error": f"Catálogo indisponível (sem internet?): {e}"}, status_code=502)


async def download_route(request):
    b = await request.json()
    zid = re.sub(r"[^\w.-]", "", b.get("id", ""))
    url = b.get("url") or _meta(zid).get("url") or url_for(zid)
    if not (url.startswith("https://") and url.endswith(".zim") and zid):
        raise HTTPException(400)
    return JSONResponse({"started": tasks.start(f"zim:{zid}", download, url, zid, b.get("title", ""))})


async def cancel_route(request):
    zid = re.sub(r"[^\w.-]", "", request.query_params.get("id", ""))
    if tasks.get(f"zim:{zid}").get("state") == "running":
        _cancel.add(zid)  # a tarefa apaga o arquivo parcial ao parar
    else:
        (ZIM / f"{zid}.zim.part").unlink(missing_ok=True)
        (ZIM / f"{zid}.zim.part.json").unlink(missing_ok=True)
        (ZIM / f"{zid}.zim.json").unlink(missing_ok=True)
    return JSONResponse({"ok": True})


async def delete_route(request):
    zid = re.sub(r"[^\w.-]", "", request.query_params.get("id", ""))
    _open.pop(zid, None)
    (ZIM / f"{zid}.zim").unlink(missing_ok=True)
    return JSONResponse({"ok": True})


async def search(request):
    from libzim.search import Query, Searcher
    from libzim.suggestion import SuggestionSearcher
    a, q = archive(request.path_params["zim"]), request.query_params.get("q", "").strip()
    if not q:
        return JSONResponse([])
    paths = list(SuggestionSearcher(a).suggest(q).get_results(0, 8))
    if a.has_fulltext_index:
        for r in Searcher(a).search(Query().set_query(q)).get_results(0, 25):
            p = getattr(r, "path", r)
            if p not in paths:
                paths.append(p)
    out = []
    for p in paths[:30]:
        try:
            out.append({"path": p, "title": a.get_entry_by_path(p).title})
        except Exception:
            pass
    return JSONResponse(out)


async def content(request):
    """Serve qualquer item do ZIM (HTML, imagens, CSS). Os links relativos do artigo continuam funcionando."""
    zid, path = request.path_params["zim"], request.path_params.get("path", "")
    a = archive(zid)
    if not path:
        return RedirectResponse(f"/api/wiki/c/{zid}/{a.main_entry.get_item().path}")
    try:
        e = a.get_entry_by_path(path)
    except KeyError:
        raise HTTPException(404)
    if e.is_redirect:
        return RedirectResponse(f"/api/wiki/c/{zid}/{e.get_redirect_entry().path}")
    it = e.get_item()
    return Response(bytes(it.content), media_type=it.mimetype, headers={"Cache-Control": "max-age=86400"})


def info():
    if not have_libzim():
        return {"state": "missing"}
    return {"state": "ready" if installed() else "empty"}


def routes():
    ZIM.mkdir(parents=True, exist_ok=True)
    return [Route("/status", status), Route("/catalog", catalog_route), Route("/download", download_route, methods=["POST"]),
            Route("/delete", delete_route, methods=["POST"]), Route("/cancel", cancel_route, methods=["POST"]),
            Route("/s/{zim}", search),
            Route("/c/{zim}", content), Route("/c/{zim}/{path:path}", content)]


def startup():
    __import__("threading").Timer(8, resume_all).start()  # downloads interrompidos continuam sozinhos
