"""Mapas offline: PMTiles (vetorial, arquivo único) + rotas com Valhalla + busca de lugares."""
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import tarfile
import io
from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from starlette.concurrency import run_in_threadpool

from .. import config, geoindex, net, tasks, vendor

# bbox = minLon,minLat,maxLon,maxLat. "geofabrik" = caminho do extrato OSM para rotas.
REGIONS = {
    "mundo-base": {"name": "Mundo (visão geral, zoom baixo)", "bbox": None, "maxzoom": 6, "hint": "poucas dezenas de MB"},
    "brasil": {"name": "Brasil completo", "bbox": "-74.0,-34.0,-28.8,5.4", "geofabrik": "south-america/brazil"},
    "norte": {"name": "Região Norte", "bbox": "-74.0,-13.7,-45.7,5.3", "geofabrik": "south-america/brazil/norte"},
    "nordeste": {"name": "Região Nordeste", "bbox": "-48.8,-18.4,-34.7,-1.0", "geofabrik": "south-america/brazil/nordeste"},
    "centro-oeste": {"name": "Região Centro-Oeste", "bbox": "-61.7,-24.1,-45.9,-7.3", "geofabrik": "south-america/brazil/centro-oeste"},
    "sudeste": {"name": "Região Sudeste", "bbox": "-53.2,-25.4,-39.6,-14.2", "geofabrik": "south-america/brazil/sudeste"},
    "sul": {"name": "Região Sul", "bbox": "-57.7,-33.8,-48.0,-22.5", "geofabrik": "south-america/brazil/sul"},
    "mundo": {"name": "Mundo completo", "bbox": None, "hint": "mais de 100 GB — só com muito espaço"},
}
log = logging.getLogger("ssd.mapas")
MAPS = config.DIRS["maps"]
ROUTING = config.DIRS["routing"]


# ---------- ferramenta pmtiles ----------
def pmtiles_bin():
    local = config.DIRS["bin"] / f"pmtiles{config.EXE}"
    return config.which("pmtiles") or (str(local) if local.exists() else None)


def ensure_pmtiles(progress):
    if pmtiles_bin():
        return pmtiles_bin()
    progress(msg="Baixando a ferramenta pmtiles…")
    arch = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower(), "x86_64")
    # descobre a versão pelo redirecionamento de /releases/latest (não depende da API, que tem limite de uso)
    with net.urlopen("https://github.com/protomaps/go-pmtiles/releases/latest", timeout=30) as r:
        final = r.geturl()
    tag = final.rsplit("/", 1)[-1]
    osname, ext = ("Windows", "zip") if config.WINDOWS else ("Linux", "tar.gz")
    url = f"https://github.com/protomaps/go-pmtiles/releases/download/{tag}/go-pmtiles_{tag.lstrip('v')}_{osname}_{arch}.{ext}"
    data = net.get(url, timeout=180)
    dest = config.DIRS["bin"] / f"pmtiles{config.EXE}"
    if config.WINDOWS:
        import zipfile
        dest.write_bytes(zipfile.ZipFile(io.BytesIO(data)).read("pmtiles.exe"))
        return str(dest)
    tf = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
    dest.write_bytes(tf.extractfile("pmtiles").read())
    dest.chmod(0o755)
    return str(dest)


def latest_build_url():
    builds = json.loads(net.get("https://build-metadata.protomaps.dev/builds.json", timeout=30))
    key = sorted(b["key"] for b in builds)[-1]
    return f"https://build.protomaps.com/{key}"


def region_geojson(rid):
    """Contorno oficial da região/estado (arquivo .poly da Geofabrik) convertido para GeoJSON.
    Com ele o recorte do mapa leva só aquela área (ex.: Sul = PR, SC e RS), não o retângulo em volta."""
    gf = REGIONS.get(rid, {}).get("geofabrik")
    if not gf:
        return None
    f = MAPS / "contornos" / f"{rid}.geojson"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        with net.urlopen(f"https://download.geofabrik.de/{gf}.poly", 60) as r:
            text = r.read().decode("utf-8", "replace")
        polys, ring, hole = [], None, False
        for line in text.splitlines()[1:]:
            s = line.strip()
            if not s:
                continue
            if ring is None:
                if s == "END":
                    break
                ring, hole = [], s.startswith("!")
            elif s == "END":
                ring.append(ring[0])
                if hole and polys:
                    polys[-1].append(ring)
                elif not hole:
                    polys.append([ring])
                ring = None
            else:
                x, y = s.split()[:2]
                ring.append([float(x), float(y)])
        gj = {"type": "Feature", "properties": {}, "geometry": {"type": "MultiPolygon", "coordinates": polys}}
        f.write_text(json.dumps(gj))
    return f


def download_region(progress, rid):
    r = REGIONS[rid]
    if rid == "mundo":
        shutil.rmtree(MAPS / "mundo.tmp", ignore_errors=True)
    exe = ensure_pmtiles(progress)
    progress(msg="Procurando a versão mais recente do mapa…")
    url = latest_build_url()
    tmp, out = MAPS / f"{rid}.pmtiles.part", MAPS / f"{rid}.pmtiles"
    if rid == "mundo":
        cmd = ["curl", "-L", "--fail", "-A", net.USER_AGENT, "-C", "-", "-o", str(tmp), url]  # planeta inteiro, retomável
    else:
        cmd = [exe, "extract", url, str(tmp), "--download-threads=16", "--overfetch=0.2"]  # padrão: 4 conexões e 5%: lento
        try:
            shape = region_geojson(rid)
        except OSError as e:
            log.warning("Contorno de %s indisponível (%s); usando o retângulo", rid, e)
            shape = None
        if shape:
            cmd.append(f"--region={shape}")
        elif r.get("bbox"):
            cmd.append(f"--bbox={r['bbox']}")
        if r.get("maxzoom"):
            cmd.append(f"--maxzoom={r['maxzoom']}")
    progress(msg="Baixando… (pode demorar; o progresso aparece abaixo)")
    p = subprocess.Popen(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", bufsize=1)
    for chunk in iter(lambda: p.stderr.readline(), ""):
        line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]|\r", " ", chunk).strip()
        if line:
            progress(msg=line[-120:])
    if p.wait() != 0:
        raise RuntimeError("Falha no download do mapa (veja a conexão e o espaço em disco)")
    os.replace(tmp, out)
    progress(msg=f"{out.stat().st_size / 1e6:.0f} MB")


def installed_maps():
    return [{"id": f.stem, "name": REGIONS.get(f.stem, {}).get("name", f.stem), "size_mb": round(f.stat().st_size / 1e6),
             "routing": (ROUTING / f.stem / "config.json").exists()} for f in sorted(MAPS.glob("*.pmtiles"))]


# ---------- rotas (Valhalla via pyvalhalla) ----------
_actors = {}


def have_valhalla():
    try:
        import valhalla  # noqa
        return True
    except ImportError:
        return False


# Etapas do valhalla_build_tiles, reconhecidas pela linha do registro que marca o INÍCIO de cada uma.
# Antes, "restriction" casava já com "Finished with N simple turn restrictions" (lida junto com as relações, no começo),
# então a tela pulava para a etapa 9 em segundos e ficava nela durante quase toda a montagem.
# (começo da mensagem — expressão regular —, nome na tela, onde a etapa começa em % do tempo total — média aproximada de regiões grandes)
STAGES = [("parsing ways", "lendo as ruas", 0), ("parsing relations", "lendo as relações", 12),
          ("parsing nodes", "lendo os pontos", 15), ("creating graph edges", "ligando as ruas", 25),
          (r"building \d+ tiles", "montando os blocos", 32), ("enhancing local graph", "completando os dados", 45),
          ("hierarchybuilder", "separando vias principais", 60), ("creating shortcuts", "criando atalhos", 70),
          ("adding complex turn restrictions", "proibições de conversão", 77),
          ("validating, finishing", "conferindo e gravando os blocos", 82), ("cleaning up temporary", "limpando", 98)]


def stage_of(line):
    """Índice da etapa que começa nesta linha do registro (ou None)."""
    low = line.lower()
    i = low.find("[info] ")
    if i < 0:   # o lançador repete o comando (com o caminho do arquivo) e avisos citam outras coisas
        return None
    msg = low[i + 7:]   # a etapa é o começo da mensagem ("Parsing ways...", "Building 12 tiles with 4 threads...")
    return next((n for n, (k, _, _) in enumerate(STAGES) if re.match(k, msg)), None)


# Códigos de saída de quando o próprio motor quebra (não é erro nos dados): no Windows, 0xC0000409 e 0xC0000005;
# no Linux, morte por sinal (SIGSEGV/SIGABRT/SIGBUS).
CRASH_CODES = {3221226505: "0xC0000409", 3221225477: "0xC0000005", -11: "SIGSEGV", -6: "SIGABRT", -7: "SIGBUS"}
# etapa a partir da qual dá para retomar sem ler o arquivo de ruas de novo (STAGES[4] = montando os blocos)
RESUME_FROM = 4


def build_threads():
    """Threads para o valhalla_build_tiles. No Windows, o Valhalla 3.9 quebra de vez em quando com muitas threads
    (testado com 12 núcleos: 3 quebras em 10 com 11 threads na etapa enhance, nenhuma em 11 com 4).
    Com 4 a montagem da Região Sul levou ~1 min 45 s, quase o mesmo que com 11."""
    n = max(1, (os.cpu_count() or 2) - 1)
    return min(n, 4) if config.WINDOWS else n


def _build_error(lines, code=None):
    """Explica a falha em português. As últimas linhas costumam ser só o rastro do lançador em Python."""
    text = "\n".join(lines).lower()
    if "bad_alloc" in text or "memoryerror" in text or "out of memory" in text:
        return "faltou memória (RAM). Feche outros programas ou escolha uma região menor"
    if "no space left" in text or "not enough space" in text:
        return "faltou espaço no disco"
    if any(k in text for k in ("pbf_error", "pbf error", "zlib", "invalid blob", "unexpected end of file")):
        return "o arquivo de ruas baixado estava corrompido"
    if code in CRASH_CODES:
        return f"o motor de rotas travou (código {CRASH_CODES[code]})"
    for line in reversed(lines):
        low = line.lower()
        if "with args:" in low or "calledprocesserror" in low or "traceback" in low:
            continue
        if any(k in low for k in ("[error]", "exception", "terminate", "what():")):
            return line[-160:]
    return f"o motor de rotas parou com o código {code}" if code is not None else "sem detalhes"


def _build_cmd():
    """Chama o valhalla_build_tiles do pyvalhalla direto (com as DLLs dele no PATH, como faz o lançador em Python):
    assim o código de saída é o verdadeiro, não o 1 do lançador."""
    import sys
    import valhalla
    pkg = Path(valhalla.__file__).parent
    exe = pkg / "bin" / f"valhalla_build_tiles{config.EXE}"
    scripts = str(Path(sys.executable).parent)
    path = os.environ.get("PATH", "")
    if config.WINDOWS:
        path = str(pkg.parent / "pyvalhalla.libs") + os.pathsep + path
    env = dict(os.environ, PATH=scripts + os.pathsep + path)
    if not exe.exists():   # pyvalhalla diferente: usa o lançador
        exe = shutil.which("valhalla_build_tiles", path=env["PATH"]) or str(Path(scripts) / f"valhalla_build_tiles{config.EXE}")
    return str(exe), env


def _run_build(progress, building, pbf, start=None, end=None):
    """Roda a montagem. Devolve (erro ou None, código de saída, última etapa vista)."""
    exe, env = _build_cmd()
    cmd = [exe, "-c", str(building)] + (["-s", start] if start else []) + (["-e", end] if end else []) + [str(pbf)]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", bufsize=1, env=env)
    tail, cur = [], RESUME_FROM - 1 if start else -1
    for line in p.stdout:
        line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line).strip()
        if line:
            tail = (tail + [line])[-40:]
            step = stage_of(line)
            if step is not None and step > cur:  # só avança
                cur = step
                _, name, pct = STAGES[step]
                progress(pct, 100, f"Montando as rotas: etapa {step + 1} de {len(STAGES)} ({name})")
    code = p.wait()
    if code == 0:
        return None, 0, cur
    m = re.search(r"exit status (-?\d+)|died with <signals\.(sig\w+)", "\n".join(tail).lower())
    if m:   # passou pelo lançador em Python: o código verdadeiro está na mensagem dele
        code = int(m.group(1)) if m.group(1) else {"sigsegv": -11, "sigabrt": -6, "sigbus": -7}.get(m.group(2), code)
    log.error("Rotas: valhalla_build_tiles saiu com %s. Últimas linhas:\n%s", code, "\n".join(tail))
    return _build_error(tail, code), code, cur


def _clear_levels(tiles):
    """Apaga os blocos já gravados (pastas 0, 1, 2…), mas mantém os arquivos temporários *.bin da leitura das ruas."""
    for sub in tiles.iterdir():
        if sub.is_dir():
            shutil.rmtree(sub, ignore_errors=True)


def build_routing(progress, rid, pbf_url=None):
    import valhalla
    gf = REGIONS.get(rid, {}).get("geofabrik")
    if not gf and not pbf_url:
        raise RuntimeError("Sem dados de rota para esta região")
    d = ROUTING / rid
    work = ROUTING / f"{rid}.montando"     # monta ao lado: se falhar, as rotas que já existiam continuam valendo
    pbf = ROUTING / f"{rid}.osm.pbf"       # fora da pasta da região: uma tentativa que falhar não baixa tudo de novo
    url = pbf_url or f"https://download.geofabrik.de/{gf}-latest.osm.pbf"
    for attempt in range(2):
        shutil.rmtree(work, ignore_errors=True)   # recomeça limpo (uma tentativa anterior pode ter parado no meio)
        (work / "tiles").mkdir(parents=True)      # o get_config exige que a pasta já exista
        reused = pbf.exists()
        if not reused:
            net.download(url, pbf, progress=progress, label="Baixando dados de ruas")
        # tile_extract vazio: usa a pasta de tiles; verbose: mostra o andamento da montagem na tela
        cfg = valhalla.get_config(tile_extract="", tile_dir=str(work / "tiles"), verbose=True)
        cfg["mjolnir"]["concurrency"] = build_threads()
        building = work / "config.building.json"
        building.write_text(json.dumps(cfg))
        progress(0, 100, "Montando as rotas…")
        err, code, stage = _run_build(progress, building, pbf)
        if err and code in CRASH_CODES:
            # o motor quebrou sozinho (acontece com várias threads): tenta de novo com uma só, retomando dos blocos
            # se a leitura das ruas já tinha terminado
            log.warning("Rotas: o motor quebrou (%s) na etapa %s; tentando de novo com 1 thread", CRASH_CODES[code], stage + 1)
            progress(msg="O motor de rotas travou; tentando de novo com uma thread só (mais devagar)…")
            cfg["mjolnir"]["concurrency"] = 1
            building.write_text(json.dumps(cfg))
            resume = stage >= RESUME_FROM
            if resume:
                _clear_levels(work / "tiles")
            else:
                shutil.rmtree(work / "tiles", ignore_errors=True); (work / "tiles").mkdir()
            err, code, stage = _run_build(progress, building, pbf, start="build" if resume else None)
        if not err:
            break
        shutil.rmtree(work, ignore_errors=True)   # não deixa meia montagem para trás
        if "corrompido" in err:
            pbf.unlink(missing_ok=True)        # senão toda nova tentativa falharia com o mesmo arquivo estragado
            if reused and attempt == 0:
                progress(msg="O arquivo de ruas guardado estava estragado; baixando de novo…")
                continue
        raise RuntimeError(f"A montagem das rotas falhou: {err}")
    # troca a montagem antiga pela nova só agora que deu certo
    _actors.pop(rid, None)                 # solta os dados antigos antes de apagar a pasta
    shutil.rmtree(d, ignore_errors=True)
    work.rename(d)
    pbf.unlink(missing_ok=True)
    progress(100, 100, "Rotas prontas")
    cfg["logging"]["type"] = ""            # no uso diário, o motor não escreve nada no console
    cfg["mjolnir"]["tile_dir"] = str(d / "tiles")
    (d / "config.json").write_text(json.dumps(cfg))   # só agora a região conta como "com rotas"
    (d / "config.building.json").unlink(missing_ok=True)
    progress(msg="Rotas prontas")


def _in_bbox(rid, lon, lat):
    bb = REGIONS.get(rid, {}).get("bbox")
    if not bb:
        return True  # mundo ou região própria: não dá para saber pela caixa, quem decide é o locate
    x0, y0, x1, y1 = map(float, bb.split(","))
    return x0 - 0.5 <= lon <= x1 + 0.5 and y0 - 0.5 <= lat <= y1 + 0.5


def _actor(rid):
    import valhalla
    if rid not in _actors:
        _actors[rid] = valhalla.Actor(str(ROUTING / rid / "config.json"))
    return _actors[rid]


def _covered(actor, pts, mode):
    """Quais pontos têm rua por perto nos dados desta região. O locate não dá erro fora da área:
    devolve a lista de ruas vazia — antes isso era tratado como sucesso e a primeira região sempre era escolhida."""
    res = actor.locate({"locations": [{"lon": p[0], "lat": p[1]} for p in pts], "costing": mode})
    res = res if isinstance(res, list) else json.loads(res)
    return [bool(r.get("edges")) for r in res]


def actor_for(pts, mode="auto"):
    """Escolhe a região com rotas que cobre todos os pontos. Devolve (actor, erro)."""
    rids = [m["id"] for m in installed_maps() if m["routing"]]
    if not rids:
        return None, "no_routing_data"
    # primeiro as regiões cuja caixa contém os pontos (não carrega à toa os dados das outras)
    rids.sort(key=lambda r: not all(_in_bbox(r, p[0], p[1]) for p in pts))
    seen = [False] * len(pts)   # pontos que alguma região cobre
    for rid in rids:
        try:
            a = _actor(rid)
            cov = _covered(a, pts, mode)
        except Exception:
            log.exception("Rotas: falha ao consultar a região %s", rid)
            _actors.pop(rid, None)
            continue
        if all(cov):
            return a, None
        seen = [x or y for x, y in zip(seen, cov)]
    if not any(seen):
        return None, "no_routing_data"
    # cada ponto está em alguma região, mas não há uma que tenha todos: origem e destino em regiões diferentes;
    # senão, algum ponto está longe de qualquer rua (ou fora de todas as regiões com rotas)
    return None, "cross_region" if all(seen) else "far_from_road"


# mensagens do Valhalla (em inglês) -> códigos que a tela traduz
_ROUTE_ERRORS = [("no suitable edges", "far_from_road"), ("max distance", "too_far"), ("exceeds the max", "too_far"),
                 ("no path could be found", "no_path"), ("unconnected regions", "no_path"),
                 ("failed to find a route", "no_path"), ("no route", "no_path")]


def route_error_code(msg):
    low = str(msg).lower()
    return next((code for k, code in _ROUTE_ERRORS if k in low), "route_failed")


# ---------- busca de lugares ----------
SEARCH_DB = MAPS / "busca.db"
_sdb = None
_index_lock = __import__("threading").Lock()


def search_db():
    global _sdb
    if _sdb is None:
        _sdb = geoindex.open_db(str(SEARCH_DB))
    return _sdb


def index_state():
    """{mapa: nomes indexados}; mapas novos ou trocados não aparecem."""
    try:
        rows = search_db().execute("SELECT map, mtime, count FROM indexed").fetchall()
    except Exception:
        return {}
    out = {}
    for m, mtime, count in rows:
        f = MAPS / f"{m}.pmtiles"
        if f.exists() and int(f.stat().st_mtime) == mtime:
            out[m] = count
    return out


def index_map(progress, mid):
    with _index_lock:  # um de cada vez: poupa disco e CPU
        log.info("Busca: indexando o mapa %s…", mid)
        n = geoindex.build(str(MAPS / f"{mid}.pmtiles"), str(SEARCH_DB), mid, progress)
        log.info("Busca: mapa %s pronto (%d nomes)", mid, n)


def index_missing():
    have = index_state()
    for m in installed_maps():
        if m["id"] not in have and m["id"] != "mundo" and not tasks.get(f"index:{m['id']}").get("state") == "running":
            tasks.start(f"index:{m['id']}", index_map, m["id"])


_ONLINE_PT = {"house": "endereço", "building": "prédio", "residential": "rua", "primary": "avenida", "secondary": "rua",
              "tertiary": "rua", "road": "rua", "street": "rua", "city": "cidade", "town": "cidade", "village": "vila",
              "suburb": "bairro", "neighbourhood": "bairro", "postcode": "CEP", "state": "estado", "country": "país"}


def _online_tipo(r):
    t = r.get("type") or r.get("addresstype") or ""
    if t in _ONLINE_PT:
        return _ONLINE_PT[t]
    pt = geoindex.KIND_PT.get(t, "")
    return pt.split()[0] if pt else ("endereço" if r.get("category") in ("place", "building") else "lugar")


def online_search(q, lat=None, lon=None):
    """Endereços completos (com número) pela internet, no OpenStreetMap (Nominatim). Só quando o usuário busca."""
    import urllib.parse
    params = {"q": q, "format": "jsonv2", "limit": 8, "accept-language": "pt-BR", "addressdetails": 1}
    if lat is not None:
        params["viewbox"] = f"{lon - 1},{lat + 1},{lon + 1},{lat - 1}"
    data = json.loads(net.get("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params), timeout=8))
    out = []
    for r in data:
        a = r.get("address", {})
        near = a.get("city") or a.get("town") or a.get("village") or a.get("municipality") or a.get("state")
        name = r.get("name") or r["display_name"].split(",")[0]
        if a.get("road") and a.get("house_number"):
            name = f"{a['road']}, {a['house_number']}"
        out.append({"name": name, "tipo": _online_tipo(r), "near": near, "lon": float(r["lon"]),
                    "lat": float(r["lat"]), "online": True, "full": r.get("display_name"),
                    "km": round(geoindex.km(lat, lon, float(r["lat"]), float(r["lon"])), 1) if lat is not None else None})
    return out


async def search(request):
    qp = request.query_params
    q = qp.get("q", "").strip()[:120]
    lat = float(qp["lat"]) if qp.get("lat") else None
    lon = float(qp["lon"]) if qp.get("lon") else None
    if not q:
        return JSONResponse({"results": []})
    c = geoindex.parse_coords(q)
    if c:  # digitou coordenadas: vai direto
        return JSONResponse({"results": [{"name": f"{c[0]:.5f}, {c[1]:.5f}", "tipo": "coordenadas", "lat": c[0], "lon": c[1]}]})
    if qp.get("online") == "1":
        try:
            return JSONResponse({"results": await run_in_threadpool(online_search, q, lat, lon)})
        except Exception as e:
            return JSONResponse({"results": [], "error": f"Sem acesso à internet agora ({e.__class__.__name__})."})
    res = await run_in_threadpool(lambda: geoindex.search(search_db(), q, lat, lon)) if SEARCH_DB.exists() else []
    pending = [m["id"] for m in installed_maps() if m["id"] != "mundo" and m["id"] not in index_state()]
    return JSONResponse({"results": res, "indexing": pending,
                         "online_ok": config.load().get("online_search", True)})


# ---------- rotas HTTP ----------
async def regions(request):
    have = {m["id"]: m for m in installed_maps()}
    return JSONResponse({
        "regions": [{"id": k, "name": v["name"], "hint": v.get("hint"), "installed": k in have,
                     "size_mb": have.get(k, {}).get("size_mb"), "routing": have.get(k, {}).get("routing", False),
                     "can_route": bool(v.get("geofabrik"))} for k, v in REGIONS.items()],
        "pmtiles_tool": bool(pmtiles_bin()), "valhalla": have_valhalla(), "vendor": vendor.installed(),
        "tasks": {k: v for k, v in tasks.all_tasks().items() if k.startswith(("map:", "route:", "vendor", "index:"))},
        "indexed": index_state(),
        "free_gb": round(shutil.disk_usage(MAPS).free / 1e9, 1), "now": __import__("time").time()})


async def start_download(request):
    b = await request.json()
    rid = b.get("id")
    if rid not in REGIONS:
        raise HTTPException(400)
    with_routes = b.get("routes", True) and bool(REGIONS[rid].get("geofabrik")) and have_valhalla()

    if with_routes:  # rotas baixam e montam ao mesmo tempo que o mapa (antes era um depois do outro)
        tasks.start(f"route:{rid}", build_routing, rid)

    def job(progress):
        download_region(progress, rid)
        if rid != "mundo":  # busca de lugares (cerca de 1 min por região)
            progress(msg="Mapa pronto; preparando a busca de lugares…")
            index_map(progress, rid)
    return JSONResponse({"started": tasks.start(f"map:{rid}", job), "routes": with_routes})


async def start_routing(request):
    rid = (await request.json()).get("id")
    if rid not in REGIONS or not have_valhalla():
        from .. import hints
        raise HTTPException(400, f"Instale com: {hints.pip('pyvalhalla')}")
    return JSONResponse({"started": tasks.start(f"route:{rid}", build_routing, rid)})


async def start_vendor(request):
    return JSONResponse({"started": tasks.start("vendor", lambda progress: vendor.install(progress))})


async def delete_region(request):
    rid = request.query_params.get("id", "")
    if rid in REGIONS:
        (MAPS / f"{rid}.pmtiles").unlink(missing_ok=True)
        try:
            geoindex.remove(str(SEARCH_DB), rid)
        except Exception:
            log.exception("Busca: falha ao remover o índice de %s", rid)
        _actors.pop(rid, None)
        shutil.rmtree(ROUTING / rid, ignore_errors=True)
        shutil.rmtree(ROUTING / f"{rid}.montando", ignore_errors=True)
    return JSONResponse({"ok": True})


_route_lock = __import__("threading").Lock()


async def route(request):
    b = await request.json()
    pts = b.get("points") or []
    mode = b.get("mode", "auto")
    try:
        pts = [[float(p[0]), float(p[1])] for p in pts]
    except (TypeError, ValueError, IndexError):
        raise HTTPException(400)
    if len(pts) < 2 or mode not in ("auto", "pedestrian", "bicycle"):
        raise HTTPException(400)
    if not have_valhalla():
        return JSONResponse({"error": "no_valhalla"}, status_code=501)

    def calc():
        # fora do laço principal: uma rota longa não trava o servidor (GPS, mapa…) enquanto é calculada.
        # Uma de cada vez: o Actor do Valhalla não é feito para ser usado por várias threads juntas.
        with _route_lock:
            a, err = actor_for(pts, mode)
            if not a:
                return {"error": err}, 404
            req = {"locations": [{"lon": p[0], "lat": p[1]} for p in pts], "costing": mode,
                   "directions_options": {"language": "pt-BR", "units": "kilometers"}}
            try:
                res = a.route(req)
            except Exception as e:
                log.info("Rota não encontrada (%s): %s", mode, e)
                return {"error": route_error_code(e), "detail": str(e)}, 422
            return (res if isinstance(res, dict) else json.loads(res)), 200
    body, status = await run_in_threadpool(calc)
    return JSONResponse(body, status_code=status)


def info():
    m = installed_maps()
    return {"state": "ready" if m else "empty", "maps": [x["id"] for x in m]}


def routes():
    MAPS.mkdir(parents=True, exist_ok=True)
    vendor.VENDOR.mkdir(parents=True, exist_ok=True)
    return [Route("/regions", regions), Route("/download", start_download, methods=["POST"]),
            Route("/routing/build", start_routing, methods=["POST"]), Route("/vendor/install", start_vendor, methods=["POST"]),
            Route("/delete", delete_region, methods=["POST"]), Route("/route", route, methods=["POST"]),
            Route("/search", search), *__import__("ssd.modules.custommaps", fromlist=["x"]).routes(),
            Mount("/tiles", StaticFiles(directory=MAPS)), Mount("/vendor", StaticFiles(directory=vendor.VENDOR))]


def startup():
    # mapas baixados antes da busca existir (ou trocados): indexa em segundo plano, sem pressa
    import threading
    threading.Timer(5, index_missing).start()
