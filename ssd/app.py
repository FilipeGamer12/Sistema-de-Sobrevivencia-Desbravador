import contextlib
import importlib
import logging

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import __version__, config
from .access import AccessControl
from .ident import ClientId
from .log import RequestLog, start_heartbeat, summary

log = logging.getLogger("ssd")
MODULES = ["system", "guides", "bible", "wiki", "mda", "maps", "gps", "ai", "mesh", "sync"]
loaded: dict = {}


async def modules_info(request):
    out = []
    for name, m in loaded.items():
        info = m.info() if hasattr(m, "info") else {}
        out.append({"id": name, **info})
    return JSONResponse(out)


class NoCacheStatic(StaticFiles):
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        r.headers["Cache-Control"] = "no-cache"
        return r


def create_app() -> Starlette:
    config.ensure()
    routes = [Route("/api/modules", modules_info)]
    for name in MODULES:
        try:
            m = importlib.import_module(f"ssd.modules.{name}")
            loaded[name] = m
            routes.append(Mount(f"/api/{name}", routes=m.routes()))
        except Exception:  # um módulo quebrado não derruba o resto
            log.exception("Falha ao carregar o módulo %s", name)
    routes.append(Mount("/", NoCacheStatic(directory=config.PKG / "web", html=True)))

    @contextlib.asynccontextmanager
    async def lifespan(app):
        banner()
        for m in loaded.values():
            if hasattr(m, "startup"):
                try: m.startup()
                except Exception: log.exception("startup %s", m.__name__)
        start_heartbeat(loaded)
        __import__("threading").Timer(20, lambda: summary(loaded)).start()  # primeiro resumo logo no início
        yield
        log.info("Encerrando o S.S.D.…")
        for m in loaded.values():
            if hasattr(m, "shutdown"):
                try: m.shutdown()
                except Exception: log.exception("shutdown %s", m.__name__)

    # gzip: app.js, textos e listas chegam ~4x menores no celular; arquivos pequenos e PDFs/mapas não são comprimidos
    skip = DEFAULT_EXCLUDED_CONTENT_TYPES + ("application/pdf", "application/octet-stream", "application/zip",
                                             "application/gzip", "application/x-tar", "application/vnd.pmtiles")
    return Starlette(routes=routes, lifespan=lifespan,
                     middleware=[Middleware(RequestLog), Middleware(ClientId), Middleware(AccessControl), Middleware(GZipMiddleware, minimum_size=1400, exclude_content_types=skip)])


def banner():
    cfg = config.load()
    log.info("S.S.D. %s iniciado · dados em %s", __version__, config.DATA)
    try:
        from .modules import system
        ips = system.lan_ips() if cfg["host"] != "127.0.0.1" else []
    except Exception:
        ips = []
    log.info("Neste computador: http://127.0.0.1:%s", cfg["port"])
    for ip in ips:
        log.info("Na rede: http://%s:%s%s", ip, cfg["port"], f"  ·  seguro (GPS do celular): https://{ip}:{cfg['https_port']}" if cfg.get("https_port") else "")
    if cfg["host"] == "127.0.0.1":
        log.info("Acesso pela rede desligado (host 127.0.0.1)")
    log.info("Módulos carregados: %s · registro completo em %s", ", ".join(loaded), config.DATA / "logs" / "ssd.log")
    log.info("Um resumo do estado aparece a cada %s min (log_interval_min na configuração; 0 desliga)", cfg.get("log_interval_min", 5))
