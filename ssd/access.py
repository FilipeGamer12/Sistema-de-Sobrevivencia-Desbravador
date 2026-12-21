"""Quais telas os outros aparelhos da rede (celulares, outros computadores) podem abrir.
O próprio computador do S.S.D. sempre vê tudo. A regra vale no servidor: esconder o botão não basta,
um aparelho bloqueado recebe "acesso negado" mesmo digitando o endereço."""
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import config

# tela -> começo dos endereços da API que ela usa (o mais específico vence)
MENUS = {
    "guias": ["/api/guides"], "biblia": ["/api/bible"], "wiki": ["/api/wiki"], "mda": ["/api/mda"], "mapa": ["/api/maps"],
    "ia": ["/api/ai"], "sala": ["/api/mesh/room", "/api/mesh/nick"], "rede": ["/api/mesh"], "ceu": [],
    "ajustes": ["/api/system/settings", "/api/system/uninstall"],
}
_PREFIXES = sorted(((p, m) for m, ps in MENUS.items() for p in ps), key=lambda x: -len(x[0]))


def is_local(request) -> bool:
    from .modules.gps import is_this_computer
    return is_this_computer(request)


def allowed(request) -> list:
    if is_local(request):
        return list(MENUS)
    return [m for m in config.load().get("client_menus", list(MENUS)) if m in MENUS]


def menu_of(path: str):
    return next((m for p, m in _PREFIXES if path == p or path.startswith(p + "/") or path.startswith(p + "?")), None)


class AccessControl:
    """Middleware ASGI: recusa a API de uma tela bloqueada para aparelhos da rede."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            menu = menu_of(scope.get("path", ""))
            if menu:
                req = Request(scope)
                if menu not in allowed(req):
                    return await JSONResponse({"error": "Acesso negado: esta tela foi bloqueada para outros aparelhos "
                                                        "nos Ajustes do computador do S.S.D."}, 403)(scope, receive, send)
        await self.app(scope, receive, send)


async def access_info(request):
    return JSONResponse({"local": is_local(request), "menus": allowed(request), "all": list(MENUS)})
