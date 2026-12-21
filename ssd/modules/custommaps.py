"""Mapas personalizados: imagens ou PDFs (já convertidos em imagem pela tela) de trilhas, acampamentos, croquis…
Cada mapa pode ser só visto (tela cheia, com zoom) ou posicionado sobre o mapa, com os 4 cantos em coordenadas."""
import json
import re
import secrets
import time

from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

from .. import config

DIR = config.DIRS["maps"] / "personalizados"
MAX_BYTES = 80 << 20
TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}
_ID = re.compile(r"^[a-z0-9]{8,24}$")


def _meta_file(mid):
    if not _ID.match(mid or ""):
        raise HTTPException(400, "Mapa inválido")
    return DIR / f"{mid}.json"


def _load(mid):
    f = _meta_file(mid)
    if not f.exists():
        raise HTTPException(404, "Mapa não encontrado")
    return json.loads(f.read_text(encoding="utf-8"))


def _save(m):
    _meta_file(m["id"]).write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")


def _valid_corners(c):
    """4 cantos [lon, lat] na ordem: em cima à esquerda, em cima à direita, embaixo à direita, embaixo à esquerda."""
    if c is None:
        return None
    try:
        pts = [[float(p[0]), float(p[1])] for p in c]
    except (TypeError, ValueError, IndexError):
        raise HTTPException(400, "Cantos inválidos")
    if len(pts) != 4 or not all(-180 <= x <= 180 and -85 <= y <= 85 for x, y in pts):
        raise HTTPException(400, "Cantos inválidos")
    return pts


async def listing(request):
    DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for f in sorted(DIR.glob("*.json")):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except ValueError:
            continue
    return JSONResponse(sorted(out, key=lambda m: m.get("created", 0), reverse=True))


async def upload(request):
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip()
    if ctype not in TYPES:
        raise HTTPException(400, "Envie uma imagem (PNG, JPG, WEBP ou GIF). PDFs são convertidos pela tela antes do envio.")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Imagem grande demais (máximo 80 MB)")
    sig = bytes(data[:12])
    if not (sig.startswith(b"\x89PNG") or sig.startswith(b"\xff\xd8") or sig[8:12] == b"WEBP" or sig.startswith(b"GIF8")):
        raise HTTPException(400, "O arquivo não é uma imagem válida")
    from urllib.parse import unquote
    name = " ".join(unquote(request.headers.get("x-name", "")).split())[:80] or "Mapa"
    try:
        w, h = int(request.headers.get("x-width", 0)), int(request.headers.get("x-height", 0))
    except ValueError:
        w = h = 0
    DIR.mkdir(parents=True, exist_ok=True)
    mid = secrets.token_hex(6)
    file = f"{mid}.{TYPES[ctype]}"
    (DIR / file).write_bytes(bytes(data))
    m = {"id": mid, "name": name, "file": file, "width": w, "height": h, "corners": None, "opacity": 0.75,
         "visible": True, "source": (request.headers.get("x-source") or "")[:20], "created": time.time()}
    _save(m)
    return JSONResponse(m)


async def update(request):
    b = await request.json()
    m = _load(b.get("id"))
    if "name" in b:
        m["name"] = " ".join(str(b["name"]).split())[:80] or m["name"]
    if "corners" in b:
        m["corners"] = _valid_corners(b["corners"])
    if "opacity" in b:
        m["opacity"] = max(0.1, min(1.0, float(b["opacity"])))
    if "visible" in b:
        m["visible"] = bool(b["visible"])
    _save(m)
    return JSONResponse(m)


async def delete(request):
    m = _load((await request.json()).get("id"))
    (DIR / m["file"]).unlink(missing_ok=True)
    _meta_file(m["id"]).unlink(missing_ok=True)
    return JSONResponse({"ok": True})


async def image(request):
    name = request.path_params["name"]
    f = DIR / name
    if not re.fullmatch(r"[a-z0-9]{8,24}\.(png|jpg|webp|gif)", name) or not f.exists():
        raise HTTPException(404)
    return FileResponse(f, headers={"Cache-Control": "max-age=31536000, immutable"})


def routes():
    return [Route("/custom", listing), Route("/custom/upload", upload, methods=["POST"]),
            Route("/custom/update", update, methods=["POST"]), Route("/custom/delete", delete, methods=["POST"]),
            Route("/custom/img/{name}", image)]
