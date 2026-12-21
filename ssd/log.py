"""Registro (log) do S.S.D.: mensagens com hora no console e num arquivo (dados/logs/ssd.log, com rodízio).
Além dos eventos (aparelho novo, tarefa iniciada/terminada, erro), um resumo periódico mostra que tudo está vivo:
há quanto tempo está no ar, aparelhos conectados, pedidos, CPU, memória, tarefas e estado dos módulos."""
import logging
import logging.handlers
import os
import sys
import threading
import time
import traceback

from . import config

log = logging.getLogger("ssd")
START = time.time()
_ready = False


def setup():
    global _ready
    if _ready:
        return
    _ready = True
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(errors="replace")  # console do Windows sem UTF-8: troca o caractere em vez de quebrar
        except Exception:
            pass
    log.setLevel(logging.DEBUG)
    con = logging.StreamHandler(sys.stderr)
    con.setLevel(logging.DEBUG if os.environ.get("SSD_DEBUG") else logging.INFO)
    con.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S"))
    log.addHandler(con)
    try:
        d = config.DATA / "logs"
        d.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(d / "ssd.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s [%(name)s] %(message)s"))
        log.addHandler(fh)
    except OSError:
        pass
    log.propagate = False
    # erros do servidor web e de threads também vão para o registro
    for name in ("uvicorn.error",):
        lg = logging.getLogger(name)
        lg.handlers = [h for h in log.handlers]
        lg.propagate = False
    threading.excepthook = lambda a: log.error("Erro numa tarefa em segundo plano (%s): %s\n%s", a.thread.name if a.thread else "?",
                                               a.exc_value, "".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)).rstrip())


# ---------- números para o resumo ----------
stats = {"requests": 0, "errors": 0, "clients": {}}   # clients: ip -> (última vez, descrição)


def _agent(ua: str) -> str:
    ua = ua or ""
    dev = "Android" if "Android" in ua else "iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else \
        "Windows" if "Windows" in ua else "Mac" if "Macintosh" in ua else "Linux" if "Linux" in ua else "?"
    br = "Edge" if "Edg/" in ua else "Firefox" if "Firefox" in ua else "Chrome" if "Chrome" in ua else \
        "Safari" if "Safari" in ua else ("janela do S.S.D." if "pywebview" in ua.lower() or not ua else "navegador")
    return f"{dev}, {br}"


class RequestLog:
    """Middleware ASGI leve: conta pedidos, anota aparelhos novos, registra erros e pedidos lentos."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        stats["requests"] += 1
        ip = (scope.get("client") or ("?",))[0]
        now = time.time()
        if ip not in stats["clients"]:
            ua = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"user-agent"), "")
            desc = _agent(ua)
            log.info("Aparelho conectado: %s (%s)%s", ip, desc, " via https" if scope.get("scheme") == "https" else "")
            stats["clients"][ip] = (now, desc)
        else:
            stats["clients"][ip] = (now, stats["clients"][ip][1])
        status = {}

        async def _send(msg):
            if msg["type"] == "http.response.start":
                status["code"] = msg["status"]
            await send(msg)
        path = scope.get("path", "")
        try:
            await self.app(scope, receive, _send)
        except Exception:
            stats["errors"] += 1
            log.exception("Erro ao atender %s %s (de %s)", scope.get("method"), path, ip)
            raise
        dt = time.time() - now
        code = status.get("code", 0)
        if code >= 500:
            stats["errors"] += 1
            log.warning("%s %s → %s (de %s)", scope.get("method"), path, code, ip)
        elif dt > 3 and not path.startswith(("/api/ai/chat", "/api/maps/tiles", "/api/guides/files", "/api/wiki/c")):
            log.info("Pedido lento: %s %s levou %.1f s", scope.get("method"), path, dt)


# ---------- resumo periódico ----------
def _rss_mb():
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + \
                           [(n, ctypes.c_size_t) for n in ("Peak", "WorkingSetSize", "QPPeak", "QPPool", "QNPPeak",
                                                           "QNPPool", "Pagefile", "PeakPagefile")]
            c = PMC(); c.cb = ctypes.sizeof(c)
            k = ctypes.WinDLL("kernel32")
            k.GetCurrentProcess.restype = wintypes.HANDLE  # sem isso o identificador é cortado em 64 bits
            f = k.K32GetProcessMemoryInfo
            f.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            f(k.GetCurrentProcess(), ctypes.byref(c), c.cb)
            return c.WorkingSetSize / 1e6
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6
    except Exception:
        return 0


def _dur(s):
    s = int(s)
    return f"{s // 86400}d{s // 3600 % 24:02d}h" if s >= 86400 else f"{s // 3600}h{s // 60 % 60:02d}" if s >= 3600 else f"{s // 60}min"


def summary(modules: dict, last=[0, time.time(), time.process_time()]):  # noqa: B006 (memória entre chamadas)
    from . import tasks
    now, cpu = time.time(), time.process_time()
    cpu_pct = 100 * (cpu - last[2]) / max(1e-6, now - last[1]) / (os.cpu_count() or 1)
    reqs = stats["requests"] - last[0]
    last[:] = [stats["requests"], now, cpu]
    recent = [d for t, d in stats["clients"].values() if now - t < 300]
    parts = [f"no ar há {_dur(now - START)}", f"{len(recent)} aparelho(s) nos últimos 5 min",
             f"{reqs} pedidos", f"CPU {cpu_pct:.0f}%", f"memória {_rss_mb():.0f} MB"]
    if stats["errors"]:
        parts.append(f"{stats['errors']} erro(s) desde o início")
    log.info("Resumo: " + " · ".join(parts))
    states = []
    for name, m in modules.items():
        try:
            i = m.info() if hasattr(m, "info") else {}
        except Exception as e:  # noqa
            i = {"state": f"erro ({e})"}
        extra = i.get("count") or i.get("maps") or i.get("versions") or ""
        if isinstance(extra, list):
            extra = ",".join(map(str, extra))
        states.append(f"{name}={i.get('state', '?')}{f'({extra})' if extra else ''}")
    log.info("Módulos: " + " ".join(states))
    for k, v in tasks.all_tasks().items():
        if v["state"] == "running":
            pct = f" {100 * v['done'] // v['total']}%" if v.get("total") else ""
            log.info("Tarefa em andamento: %s%s há %s — %s", k, pct, _dur(now - v.get("started", now)), (v.get("msg") or "")[:100])


def start_heartbeat(modules: dict):
    every = config.load().get("log_interval_min", 5)
    if not every:
        return

    def loop():
        while True:
            time.sleep(every * 60)
            try:
                summary(modules)
            except Exception:
                log.exception("Falha ao montar o resumo")
    threading.Thread(target=loop, daemon=True, name="resumo").start()
