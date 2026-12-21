import json
import os
import platform
import re
import shutil
import socket
import sys
import subprocess
import threading
import time

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import Route

from .. import __version__, config, hints, tasks

_mdns = None


def lan_ips() -> list[str]:
    ips = []
    try:
        if sys.platform == "win32":
            raise OSError  # no Windows não existe "ip": vai direto ao método do socket
        out = subprocess.run(["ip", "-j", "-4", "addr"], capture_output=True, text=True, timeout=3).stdout
        for itf in json.loads(out):
            if itf.get("ifname") == "lo": continue
            for a in itf.get("addr_info", []):
                ips.append(a["local"])
    except Exception:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("10.255.255.255", 1))
            ips.append(s.getsockname()[0]); s.close()
        except Exception:
            pass
    return ips


_fw = {}
_fw_lock = threading.Lock()


def firewall_state(port) -> str:
    """Windows: 'ok' se existe a regra de entrada do S.S.D., 'blocked' se o firewall está ligado sem ela.
    Sem a regra, o Windows (principalmente em rede 'Pública') recusa as conexões vindas do celular.
    A checagem leva ~2 s (netsh), então nunca bloqueia quem pergunta: devolve o último resultado
    conhecido e, se ele estiver velho, confere de novo em segundo plano."""
    if sys.platform != "win32":
        return "n/a"
    state, when = _fw.get(port, ("unknown", 0.0))
    if state != "ok" and time.time() - when > 30 and _fw_lock.acquire(blocking=False):
        def refresh():
            try:
                _fw[port] = (_check_firewall(port), time.time())
            finally:
                _fw_lock.release()
        threading.Thread(target=refresh, daemon=True).start()
    return state


def _check_firewall(port) -> str:
    state = "unknown"
    try:
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW}
        # regras "python.exe — Bloquear" (criadas quando se cancela o aviso do Windows) vencem qualquer liberação
        allr = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", "name=all", "dir=in", "verbose"],
                              capture_output=True, text=True, timeout=15, errors="replace", **flags).stdout
        exes = {os.path.normcase(p) for p in (sys.executable, getattr(sys, "_base_executable", sys.executable))}
        for block in re.split(r"\n\s*\n", allr):
            low = os.path.normcase(block)
            if any(e in low for e in exes) and re.search(r"\b(Bloquear|Block)\b", block):
                return "blocked"
        rule = subprocess.run(["netsh", "advfirewall", "firewall", "show", "rule", "name=SSD (web)", "verbose"],
                              capture_output=True, text=True, timeout=5, errors="replace", **flags)
        if rule.returncode == 0 and str(port) in rule.stdout:
            state = "ok"
        else:
            prof = subprocess.run(["netsh", "advfirewall", "show", "currentprofile", "state"],
                                  capture_output=True, text=True, timeout=5, errors="replace", **flags).stdout
            # "Estado  LIGADO" / "State  ON"; desligado = "DESLIGADO" / "OFF"
            state = "blocked" if re.search(r"\b(ON|LIGADO|ATIVADO)\b", prof.upper()) else "ok"
    except Exception:
        pass
    return state


def _meminfo():
    if sys.platform == "win32":
        try:
            import ctypes
            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong), ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]
            m = MS(); m.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return {"total_mb": m.total // 2**20, "available_mb": m.avail // 2**20}
        except Exception:
            return {}
    try:
        d = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo")}
        return {"total_mb": d["MemTotal"] // 1024, "available_mb": d["MemAvailable"] // 1024}
    except Exception:
        return {}


_static_hw = None
_cache = {}


def cached(key, ttl, fn):
    """Resultado de fn() guardado por ttl segundos (coisas que mudam pouco: IPs, ferramentas instaladas)."""
    v = _cache.get(key)
    if v and time.time() - v[1] < ttl:
        return v[0]
    r = fn()
    _cache[key] = (r, time.time())
    return r


def hardware() -> dict:
    global _static_hw
    if _static_hw is None:  # nome da CPU e arquitetura não mudam: lê uma vez só (~100 ms no Windows)
        try:
            cpu = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
        except Exception:
            cpu = platform.processor()
        _static_hw = {"cpu": cpu, "cores": os.cpu_count(), "arch": platform.machine()}
    disk = shutil.disk_usage(config.DATA if config.DATA.exists() else os.path.expanduser("~"))
    return {**_static_hw, **_meminfo(), "disk_free_gb": round(disk.free / 1e9, 1)}


def _sysinfo(cfg):
    return {
        "version": __version__, "hardware": hardware(), "ips": cached("ips", 15, lan_ips),
        "port": cfg["port"], "host": cfg["host"], "data_dir": str(config.DATA),
        "https_port": cfg["https_port"] if cfg["host"] != "127.0.0.1" else 0,
        "firewall": firewall_state(cfg["port"]) if cfg["host"] != "127.0.0.1" else "n/a",
        "tools": cached("tools", 60, lambda: {t: bool(config.which(t)) for t in
                                              ("pmtiles", "llama-server", "gpsd", "pdftotext")}),
        "hints": cached("hints", 3600, hints.all_hints),
    }


async def sysinfo(request):
    return JSONResponse(await run_in_threadpool(_sysinfo, config.load()))


async def get_settings(request):
    return JSONResponse(config.load())


async def set_settings(request):
    from ..access import is_local
    b = await request.json()
    if not is_local(request):  # quem decide o acesso e a rede é só o computador do S.S.D.
        for k in ("client_menus", "host"):
            b.pop(k, None)
    return JSONResponse(config.update(b))


async def i18n(request):
    lang = request.query_params.get("lang") or config.load()["lang"]
    f = config.PKG / "locales" / f"{lang}.json"
    if not f.exists():
        f = config.PKG / "locales" / "pt_BR.json"
    return JSONResponse(json.loads(f.read_text(encoding="utf-8")))


async def uninstall_info(request):
    from .. import uninstall
    from .gps import is_this_computer
    return JSONResponse({**await run_in_threadpool(uninstall.plan), "allowed": is_this_computer(request)})


async def uninstall_run(request):
    from .. import uninstall
    from .gps import is_this_computer
    if not is_this_computer(request):  # um celular da rede não pode desinstalar o S.S.D. do computador
        return JSONResponse({"error": "Só é possível desinstalar no computador onde o S.S.D. está instalado."}, 403)
    b = await request.json()
    if b.get("confirm") != "DESINSTALAR":
        return JSONResponse({"error": "confirmação ausente"}, 400)
    return JSONResponse(uninstall.run(bool(b.get("data")), bool(b.get("program")), bool(b.get("firewall"))))


async def task_status(request):
    return JSONResponse(tasks.all_tasks())


def startup():
    global _mdns
    cfg = config.load()
    if cfg["host"] != "127.0.0.1":
        firewall_state(cfg["port"])  # já começa a conferir em segundo plano
    if not cfg["mdns"]:
        return
    def run():
        global _mdns
        try:
            from zeroconf import ServiceInfo, Zeroconf
            ips = [socket.inet_aton(i) for i in lan_ips()]
            if not ips: return
            info = ServiceInfo("_http._tcp.local.", "SSD._http._tcp.local.", addresses=ips,
                               port=config.load()["port"], server="ssd.local.")
            _mdns = Zeroconf(); _mdns.register_service(info)
        except Exception:
            pass  # zeroconf é opcional
    threading.Thread(target=run, daemon=True).start()


def shutdown():
    if _mdns:
        try: _mdns.close()
        except Exception: pass


def info():
    return {"name": "system", "state": "ready"}


def routes():
    return [Route("/info", sysinfo), Route("/settings", get_settings), Route("/settings", set_settings, methods=["POST"]),
            Route("/i18n", i18n), Route("/tasks", task_status), Route("/access", __import__("ssd.access", fromlist=["x"]).access_info),
            Route("/uninstall", uninstall_info), Route("/uninstall", uninstall_run, methods=["POST"])]
