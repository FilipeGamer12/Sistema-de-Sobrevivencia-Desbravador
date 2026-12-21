"""Identidade de cada aparelho, assinada pelo servidor.
Antes, o aparelho se identificava só pelo código que o próprio navegador mandava (cabeçalho X-SSD-Client):
qualquer um na rede podia copiar o código de outro e se passar por ele na Sala. Agora o servidor entrega um
cookie assinado (HMAC com um segredo que só ele conhece); o cabeçalho serve apenas uma vez, para que cada aparelho
antigo continue com o mesmo id (e o mesmo apelido) depois da atualização."""
import hashlib
import hmac
import re
import secrets
from http.cookies import SimpleCookie

from . import config, db

COOKIE = "ssd_id"
_secret = None
_con = None
_VALID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def secret() -> bytes:
    global _secret
    if _secret is None:
        f = config.DATA / "segredo-aparelhos"
        if not f.exists() or len(f.read_bytes()) < 32:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(secrets.token_bytes(32))
        _secret = f.read_bytes()
    return _secret


def con():
    global _con
    if _con is None:
        _con = db.connect(config.DATA / "aparelhos.db")
        _con.execute("CREATE TABLE IF NOT EXISTS claimed(id TEXT PRIMARY KEY)")
    return _con


def sign(cid: str) -> str:
    return f"{cid}.{hmac.new(secret(), cid.encode(), hashlib.sha256).hexdigest()[:32]}"


def verify(value: str):
    cid, _, mac = (value or "").rpartition(".")
    if cid and _VALID.match(cid) and hmac.compare_digest(sign(cid), value):
        return cid
    return None


def claim(header_id: str) -> str:
    """Primeiro pedido de um aparelho sem cookie: aproveita o id antigo dele, se ninguém o pegou ainda."""
    if header_id and _VALID.match(header_id):
        try:
            con().execute("INSERT INTO claimed VALUES(?)", (header_id,)); con().commit()
            return header_id
        except Exception:  # já usado (por este aparelho antes, ou por alguém copiando): recebe um novo
            pass
    new = secrets.token_urlsafe(12)
    con().execute("INSERT OR IGNORE INTO claimed VALUES(?)", (new,)); con().commit()
    return new


class ClientId:
    """Middleware ASGI: põe o id verificado em scope["ssd_cid"] e entrega o cookie quando falta."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        jar = SimpleCookie()
        try:
            jar.load(headers.get(b"cookie", b"").decode("latin-1"))
        except Exception:
            pass
        cid = verify(jar[COOKIE].value) if COOKIE in jar else None
        new_cookie = None
        hdr = headers.get(b"x-ssd-client", b"").decode("latin-1")[:64]
        if cid is None and hdr:  # só a interface do S.S.D. manda o cabeçalho: é ela quem recebe o cookie
            cid = claim(hdr)
            new_cookie = f"{COOKIE}={sign(cid)}; Path=/; Max-Age=315360000; HttpOnly; SameSite=Lax"
        if cid:
            scope["ssd_cid"] = cid
        if not new_cookie:
            return await self.app(scope, receive, send)

        async def send_with_cookie(msg):
            if msg["type"] == "http.response.start":
                msg = {**msg, "headers": list(msg.get("headers") or []) + [(b"set-cookie", new_cookie.encode())]}
            await send(msg)
        await self.app(scope, receive, send_with_cookie)
