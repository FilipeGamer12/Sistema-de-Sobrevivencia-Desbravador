"""Posição: detecta o que existe (gpsd/serial, navegador, IP opcional, manual) e diz a precisão."""
import glob
import json
import shutil
import socket
import time

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import Route

from .. import config, net

FRESH = {"gpsd": 15, "browser": 120, "manual": 10**9, "ip": 3600}


_gpsd = {"up": False, "t": 0.0}


def gpsd_reachable():
    """gpsd está ouvindo? Resultado guardado por 15 s: no Windows, testar uma porta fechada leva ~300 ms,
    e a tela de localização pergunta a cada 3 s."""
    if time.time() - _gpsd["t"] < 15:
        return _gpsd["up"]
    up = False
    if config.WINDOWS and not config.which("gpsd"):
        up = False  # sem gpsd instalado no Windows não há o que testar
    else:
        try:
            with socket.create_connection(("127.0.0.1", 2947), timeout=0.3):
                up = True
        except OSError:
            pass
    _gpsd.update(up=up, t=time.time())
    return up


def gpsd_fix(timeout=2.0):
    try:
        s = socket.create_connection(("127.0.0.1", 2947), timeout=0.5)
        s.sendall(b'?WATCH={"enable":true,"json":true};\n')
        s.settimeout(0.5)
        end, buf = time.time() + timeout, b""
        while time.time() < end:
            try:
                buf += s.recv(4096)
            except socket.timeout:
                continue
            for line in buf.split(b"\n"):
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("class") == "TPV" and d.get("mode", 0) >= 2 and "lat" in d:
                    s.close()
                    return {"source": "gpsd", "lat": d["lat"], "lon": d["lon"], "alt": d.get("altMSL", d.get("alt")),
                            "speed": d.get("speed"), "heading": d.get("track"), "accuracy": d.get("eph") or d.get("epx"),
                            "mode": d["mode"], "time": time.time()}
        s.close()
    except OSError:
        pass
    return None


def ip_fix():
    try:
        d = json.loads(net.get("https://ipapi.co/json/", timeout=5))
        return {"source": "ip", "lat": d["latitude"], "lon": d["longitude"], "accuracy": 20000,
                "city": d.get("city"), "time": time.time()}
    except Exception:
        return None


def serial_devices():
    return sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))


# ---------- uma posição por aparelho ----------
# Cada navegador manda um identificador próprio (X-SSD-Client, guardado no aparelho). O computador do S.S.D.
# usa o receptor GPS dele (gpsd); o celular usa o GPS do celular ou o ponto que marcou — nunca a posição de outro.
_fixes: dict[str, dict] = {}
_ip_cache = {"fix": None, "t": 0.0}


def client_id(request):
    # O próprio computador do S.S.D. tem sempre o mesmo id. A janela do programa apaga o
    # armazenamento do navegador ao fechar, então o id gerado pela página mudaria a cada reinício.
    if is_this_computer(request):
        return "local"
    cid = request.scope.get("ssd_cid")  # id assinado pelo servidor (ver ssd/ident.py); o cabeçalho sozinho não vale mais
    return cid or f"ip:{request.client.host if request.client else '?'}"


def is_this_computer(request):
    """O pedido vem do próprio computador do S.S.D.? Só ele pode usar o receptor GPS ligado ao computador."""
    host = request.client.host if request.client else ""
    if host in ("127.0.0.1", "::1", "localhost", "testclient"):
        return True
    from . import system
    return host in system.cached("ips", 15, system.lan_ips)


def _ip_fix_cached():
    # a posição por IP é a da conexão com a internet (a mesma para toda a rede): guarda por 1 h
    if not _ip_cache["fix"] or time.time() - _ip_cache["t"] > FRESH["ip"]:
        _ip_cache.update(fix=ip_fix(), t=time.time())
    return _ip_cache["fix"]


async def status(request):
    # leitura do gpsd/IP pode levar segundos: roda fora do laço principal para não travar as outras telas
    return JSONResponse(await run_in_threadpool(_status, client_id(request), is_this_computer(request),
                                                request.query_params.get("ip") == "1"))


def _status(cid, local, want_ip):
    cfg = config.load()
    ser = serial_devices() if local else []
    up = gpsd_reachable() if local else False
    sources = [
        {"id": "gpsd", "available": up,
         "note": ("gpsd em execução" if up else ("Receptor serial encontrado, mas o gpsd não está rodando" if ser else "Nenhum receptor GPS detectado"))
                 if local else "O receptor GPS do computador do S.S.D. vale só para ele; este aparelho usa a própria localização"},
        {"id": "browser", "available": True, "note": "Localização deste aparelho (GPS/Wi-Fi). Em outro aparelho da rede exige o endereço https://"},
        {"id": "ip", "available": cfg["allow_ip_geolocation"], "note": "Aproximada (cidade), precisa de internet; desativada por padrão"},
        {"id": "manual", "available": True, "note": "Você marca o ponto no mapa"},
    ]
    fix = gpsd_fix() if up else None
    own = _fixes.get(cid)
    if not fix and own and time.time() - own["time"] < FRESH[own["source"]]:
        fix = own
    if not fix and want_ip and cfg["allow_ip_geolocation"]:
        fix = _ip_fix_cached()
    quality = "none"
    if fix:
        quality = "gps" if fix["source"] == "gpsd" else ("approx" if (fix.get("accuracy") or 1e9) > 100 else "good")
    return {"fix": fix, "quality": quality, "sources": sources, "serial": ser, "this_computer": local,
            "https_port": cfg.get("https_port", 0) if cfg["host"] != "127.0.0.1" else 0,
            "gpsd_installed": bool(config.which("gpsd"))}


async def post_fix(request):
    b = await request.json()
    src = b.get("source") if b.get("source") in ("browser", "manual") else "browser"
    if len(_fixes) > 500:  # limpa aparelhos que sumiram
        for k in sorted(_fixes, key=lambda k: _fixes[k]["time"])[:250]:
            _fixes.pop(k, None)
    _fixes[client_id(request)] = {"source": src, "lat": float(b["lat"]), "lon": float(b["lon"]),
                                  "accuracy": b.get("accuracy"), "alt": b.get("alt"), "speed": b.get("speed"),
                                  "heading": b.get("heading"), "time": time.time()}
    return JSONResponse({"ok": True})


def info():
    return {"state": "ready", "gpsd": gpsd_reachable()}


def routes():
    return [Route("/status", status), Route("/fix", post_fix, methods=["POST"])]
