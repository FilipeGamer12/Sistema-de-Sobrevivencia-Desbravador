"""Sincronizar estações: uma estação S.S.D. copia de outra os mapas, a Wikipédia, os mapas próprios, as páginas
salvas do MDA Wiki e os guias que ainda não tem. A cópia vai pela rede local (Wi-Fi, cabo, a rede Wi-Fi de uma
estação que compartilha internet), nunca pelo LoRa: arquivos de mapa têm centenas de MB.
Quem compartilha precisa ligar "Deixar outras estações copiarem daqui" (sync_share); quem copia é sempre o
computador da estação (os celulares não disparam cópias)."""
import json
import logging
import re
import time
import urllib.parse

from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

from .. import config, net, tasks

log = logging.getLogger("ssd.sincronizar")
TASK = "sync"
MDA_BATCH = 40


def _bases():
    from . import custommaps, mda, wiki
    return {"mapa": config.DIRS["maps"], "wiki": wiki.ZIM, "proprio": custommaps.DIR, "guia": config.DIRS["guides"],
            "mda-midia": mda.MEDIA}


KIND_PT = {"mapa": "Mapa", "wiki": "Wikipédia", "proprio": "Mapa próprio", "guia": "Guia", "mda": "MDA Wiki"}


_PATTERNS = {"mapa": r"[^/\\]+\.pmtiles", "wiki": r"[^/\\]+\.zim", "proprio": r"[a-z0-9]{8,24}\.(png|jpg|webp|gif|json)",
             "mda-midia": r"[\w.-]{1,200}"}


def _safe(kind, rel):
    """Caminho dentro da pasta do tipo; recusa ../, caminhos absolutos e arquivos de controle (.part, .json de download)."""
    base = _bases().get(kind)
    if kind in _PATTERNS and not re.fullmatch(_PATTERNS[kind], rel or ""):
        raise HTTPException(400, "Arquivo inválido")
    if base is None or not rel or rel.startswith(("/", "\\")) or ".." in re.split(r"[\\/]", rel):
        raise HTTPException(400, "Arquivo inválido")
    f = (base / rel).resolve()
    if base.resolve() not in f.parents or f.name.endswith((".part", ".part.json")) or ".zim.json" in f.name:
        raise HTTPException(400, "Arquivo inválido")
    return f


def catalog():
    """O que esta estação tem para copiar. Cada item: id, tipo, título, arquivos [(tipo, caminho, bytes)] e tamanho."""
    from . import custommaps, mda, wiki
    items = []
    maps = config.DIRS["maps"]
    for f in sorted(maps.glob("*.pmtiles")):
        items.append({"id": "mapa/" + f.name, "kind": "mapa", "title": f.stem, "files": [["mapa", f.name, f.stat().st_size]]})
    if wiki.ZIM.exists():
        titles = {}
        try:
            titles = {z["id"]: z["title"] for z in wiki.installed()}
        except Exception:  # noqa — sem libzim o título fica sendo o nome do arquivo
            pass
        for f in sorted(wiki.ZIM.glob("*.zim")):
            items.append({"id": "wiki/" + f.name, "kind": "wiki", "title": titles.get(f.stem, f.stem), "files": [["wiki", f.name, f.stat().st_size]]})
    if custommaps.DIR.exists():
        for j in sorted(custommaps.DIR.glob("*.json")):
            try:
                m = json.loads(j.read_text(encoding="utf-8"))
                img = custommaps.DIR / m["file"]
            except (ValueError, KeyError, OSError):
                continue
            if img.exists():
                items.append({"id": "proprio/" + m["id"], "kind": "proprio", "title": m.get("name") or m["id"],
                              "files": [["proprio", img.name, img.stat().st_size], ["proprio", j.name, j.stat().st_size]]})
    g = config.DIRS["guides"]
    if g.exists():
        for d in sorted(p for p in g.iterdir() if p.is_dir()):
            files = [["guia", f.relative_to(g).as_posix(), f.stat().st_size] for f in sorted(d.rglob("*"))
                     if f.is_file() and not f.name.endswith((".part", ".part.json"))]
            if files:
                items.append({"id": "guia/" + d.name, "kind": "guia", "title": _guide_title(d), "files": files})
    try:
        rows = mda.con().execute("SELECT slug, title FROM pages ORDER BY title").fetchall()
    except Exception:  # noqa
        rows = []
    for r in rows:
        items.append({"id": "mda/" + r["slug"], "kind": "mda", "title": r["title"], "files": []})
    for it in items:
        it["size"] = sum(f[2] for f in it["files"])
    return items


def _guide_title(d):
    for f in sorted(d.glob("*.md"))[:1]:
        m = re.search(r"^title:\s*(.+)$", f.read_text(encoding="utf-8", errors="replace")[:2000], re.M)
        if m:
            return re.sub(r"\s*[—-]\s*p(á|a)g(ina)?\.?\s*\d+\s*$", "", m.group(1).strip()) or d.name
    return d.name


def _share_only(request):
    if not config.load().get("sync_share"):
        raise HTTPException(403, "Esta estação não está deixando outras copiarem dela")


async def catalog_route(request):
    _share_only(request)
    items = await run_in_threadpool(catalog)
    from .mesh import _station_name
    return JSONResponse({"name": _station_name(), "version": 1, "items": items})


async def file_route(request):
    _share_only(request)
    f = _safe(request.query_params.get("k", ""), request.query_params.get("p", ""))
    if not f.is_file():
        raise HTTPException(404, "Arquivo não encontrado")
    return FileResponse(f)


async def mda_route(request):
    """Páginas salvas do MDA Wiki (o conteúdo já limpo), em lotes."""
    _share_only(request)
    from . import mda
    slugs = [s for s in request.query_params.get("slugs", "").split(",") if s][:MDA_BATCH]
    q = ",".join("?" * len(slugs))
    rows = mda.con().execute(f"SELECT slug, title, html, text, meta, saved, updated FROM pages WHERE slug IN ({q})", slugs).fetchall() if slugs else []
    return JSONResponse([dict(r) for r in rows])


# ---------- lado de quem copia ----------
def normalize(addr):
    """'192.168.0.10', '192.168.0.10:8765' ou 'http://…' -> 'http://192.168.0.10:8765'."""
    a = (addr or "").strip().rstrip("/")
    if not a:
        raise ValueError("Informe o endereço da outra estação")
    if not re.match(r"^https?://", a, re.I):
        a = "http://" + a
    u = urllib.parse.urlsplit(a)
    try:
        port = u.port or config.load().get("port", 8765)
    except ValueError:
        raise ValueError("Endereço inválido")
    if not u.hostname:
        raise ValueError("Endereço inválido")
    host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    return f"{u.scheme.lower()}://{host}:{port}"


def _get_json(url, timeout=8):
    with net.urlopen(url, timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def remote_catalog(addrs):
    """Tenta cada endereço da outra estação; devolve (endereço que respondeu, catálogo)."""
    err = None
    for a in addrs:
        try:
            base = normalize(a)
            return base, _get_json(base + "/api/sync/catalog")
        except Exception as e:  # noqa
            err = e
            code = getattr(e, "code", None)
            if code == 403:
                raise RuntimeError("A outra estação não está deixando copiar. Lá, na tela Rede, ligue “Deixar outras estações copiarem daqui”.")
    raise RuntimeError(f"Não foi possível falar com a outra estação ({err}). Ela precisa estar na mesma rede (Wi-Fi ou cabo).")


def compare(items):
    """Marca cada item como 'falta', 'tem' ou 'diferente' (mesmo nome, tamanho diferente)."""
    from . import mda
    try:
        have_mda = {r[0] for r in mda.con().execute("SELECT slug FROM pages")}
    except Exception:  # noqa
        have_mda = set()
    out = []
    for it in items:
        if it.get("kind") not in KIND_PT:
            continue
        if it["kind"] == "mda":
            state = "tem" if it["id"][4:] in have_mda else "falta"
        else:
            sizes = []
            for k, p, size in it.get("files", []):
                try:
                    f = _safe(k, p)
                except HTTPException:
                    sizes = None; break
                sizes.append(f.stat().st_size == size if f.exists() else None)
            if sizes is None:
                continue
            state = "falta" if not sizes or all(s is None for s in sizes) else "tem" if all(sizes) else "diferente"
            if it["kind"] == "proprio" and state == "diferente":
                state = "tem"  # a posição foi ajustada numa das estações: não sobrescreve
        out.append({**it, "state": state})
    return out


def pull(progress, base, items):
    from . import custommaps, guides, maps, mda
    files = [f for it in items if it["kind"] != "mda" for f in it.get("files", [])]
    slugs = [it["id"][4:] for it in items if it["kind"] == "mda"]
    total = sum(f[2] for f in files) or 1
    done = 0
    got = {"mapa": 0, "wiki": 0, "proprio": 0, "guia": 0}
    for i, (k, p, size) in enumerate(files):
        dest = _safe(k, p)
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"{base}/api/sync/file?k={urllib.parse.quote(k)}&p={urllib.parse.quote(p)}"
        label = f"Copiando {dest.name} ({i + 1} de {len(files)})"
        if k == "proprio" and dest.suffix == ".json":   # mapa próprio: a imagem chega antes da ficha
            continue
        tmp = dest.with_name(dest.name + ".sync") if dest.exists() else dest   # troca só no fim: o arquivo antigo segue em uso
        def sub(d=None, t=None, msg=None, _base=done, _size=size):
            if d is not None and t:
                progress(int(_base + _size * d / t), total, msg or label)
            elif msg:
                progress(msg=msg)
        net.download(url, tmp, progress=sub, label=label)
        if tmp != dest:
            if k == "wiki":
                from . import wiki
                wiki._open.pop(dest.stem, None)
            tmp.replace(dest)
        done += size; got[k] += 1
        progress(done, total, label)
    for k, p, size in files:   # fichas dos mapas próprios
        if k == "proprio" and p.endswith(".json"):
            m = _get_json(f"{base}/api/sync/file?k=proprio&p={urllib.parse.quote(p)}")
            ok = re.fullmatch(r"[a-z0-9]{8,24}\.(png|jpg|webp|gif)", str(m.get("file", ""))) and custommaps._ID.match(str(m.get("id", "")))
            if ok and (custommaps.DIR / m["file"]).exists() and not custommaps._meta_file(m["id"]).exists():
                custommaps._save(m); got["proprio"] += 1
    pages = 0
    for i in range(0, len(slugs), MDA_BATCH):
        progress(done, total, f"Copiando páginas do MDA Wiki ({i} de {len(slugs)})")
        rows = _get_json(f"{base}/api/sync/mda?slugs=" + ",".join(urllib.parse.quote(s, safe="") for s in slugs[i:i + MDA_BATCH]), 30)
        for r in rows:
            mda.store_copy(r)
            pages += 1
            for name in set(re.findall(r"/api/mda/media/([\w.-]{1,200})", (r.get("html") or "") + (r.get("meta") or ""))):
                if not (mda.MEDIA / name).exists():
                    try:
                        net.download(f"{base}/api/sync/file?k=mda-midia&p={urllib.parse.quote(name)}", mda.MEDIA / name)
                    except OSError as e:
                        log.info("Sincronizar: imagem %s do MDA não veio (%s)", name, e)
    if got["mapa"]:
        maps.index_missing()
    if got["guia"]:
        guides.reindex()
    parts = [f"{n} {w}" for n, w in ((got["mapa"], "mapa(s)"), (got["wiki"], "arquivo(s) da Wikipédia"), (got["proprio"], "mapa(s) próprio(s)"),
                                       (got["guia"], "arquivo(s) de guias"), (pages, "página(s) do MDA")) if n]
    progress(total, total, "Pronto: " + (", ".join(parts) if parts else "nada novo para copiar"))
    log.info("Sincronizar: copiado de %s: %s", base, ", ".join(parts) or "nada")


def _local_only(request):
    from ..access import is_local
    if not is_local(request):
        raise HTTPException(403, "Só o computador da estação pode copiar de outra estação")


async def status_route(request):
    from ..access import is_local
    from .mesh import stations_list
    st = [{"name": s["name"], "addr": s["addr"], "seen": s["seen"]} for s in stations_list() if s["addr"]]
    return JSONResponse({"local": is_local(request), "share": bool(config.load().get("sync_share")), "stations": st, "task": tasks.get(TASK)})


async def share_route(request):
    _local_only(request)
    b = await request.json()
    config.update({"sync_share": bool(b.get("on"))})
    return JSONResponse({"share": bool(config.load().get("sync_share"))})


async def compare_route(request):
    _local_only(request)
    b = await request.json()
    addrs = b.get("addrs") or [b.get("url")]
    try:
        base, cat = await run_in_threadpool(remote_catalog, [a for a in addrs if a][:4])
    except (RuntimeError, ValueError) as e:
        raise HTTPException(502, str(e))
    items = await run_in_threadpool(compare, cat.get("items", []))
    return JSONResponse({"url": base, "name": cat.get("name", "S.S.D."), "items": items})


async def pull_route(request):
    _local_only(request)
    b = await request.json()
    try:
        base = normalize(b.get("url"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    want = set(b.get("ids") or [])
    if not want:
        raise HTTPException(400, "Escolha o que copiar")
    _, cat = await run_in_threadpool(remote_catalog, [base])
    items = [it for it in await run_in_threadpool(compare, cat.get("items", [])) if it["id"] in want]
    if not tasks.start(TASK, pull, base, items):
        raise HTTPException(409, "Já há uma cópia em andamento")
    return JSONResponse({"ok": True, "count": len(items)})


def info():
    share = bool(config.load().get("sync_share"))
    return {"state": "on" if share else "off", "share": share}


def routes():
    return [Route("/catalog", catalog_route), Route("/file", file_route), Route("/mda", mda_route),
            Route("/status", status_route), Route("/share", share_route, methods=["POST"]),
            Route("/compare", compare_route, methods=["POST"]), Route("/pull", pull_route, methods=["POST"])]
