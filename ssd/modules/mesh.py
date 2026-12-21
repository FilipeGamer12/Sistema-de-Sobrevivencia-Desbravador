"""Rede local/mesh.
1) Sala local: chat entre quem abrir o S.S.D. na mesma rede (Wi-Fi, cabo, hotspot) — sem dependências.
2) Reticulum + LXMF (opcional): mensagens criptografadas ponta a ponta entre nós S.S.D., por Wi-Fi/cabo (AutoInterface),
   TCP, LoRa/Bluetooth (via RNode) ou serial. Configure interfaces extras em ~/.local/share/ssd/mesh/rns/config."""
import contextlib
import json
import signal
import threading
import time

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.routing import Route

from .. import config, db

_con = None
_rns = {"state": "off", "error": "", "router": None, "dest": None, "peers": {}, "ret": None, "room_dest": None}
ROOM_KEEP = 1000          # a sala guarda só as últimas mensagens
STATION_DAYS = 7          # estações da malha que não aparecem há mais tempo param de receber a sala


def con():
    global _con
    if _con is None:
        _con = db.connect(config.DATA / "mesh.db")
        _con.isolation_level = None  # cada comando grava na hora: várias threads (malha, servidor) usam a mesma conexão
        _con.executescript("""
        CREATE TABLE IF NOT EXISTS room(id INTEGER PRIMARY KEY, ts REAL, name TEXT, text TEXT);
        CREATE TABLE IF NOT EXISTS msgs(id INTEGER PRIMARY KEY, ts REAL, peer TEXT, outgoing INT, text TEXT);
        CREATE TABLE IF NOT EXISTS peers(hash TEXT PRIMARY KEY, name TEXT, seen REAL);
        CREATE TABLE IF NOT EXISTS nicks(client TEXT PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE);
        CREATE TABLE IF NOT EXISTS stations(hash TEXT PRIMARY KEY, name TEXT, seen REAL);
        """)
        if "client" not in {r[1] for r in _con.execute("PRAGMA table_info(room)")}:
            _con.execute("ALTER TABLE room ADD COLUMN client TEXT")
        cols = {r[1] for r in _con.execute("PRAGMA table_info(stations)")}
        for col in ("net", "addr"):   # rede Wi-Fi com internet que a estação compartilha; endereços para sincronizar
            if col not in cols:
                _con.execute(f"ALTER TABLE stations ADD COLUMN {col} TEXT")
    return _con


def _client(request):
    from .gps import client_id
    return client_id(request)


def nick_for(client):
    """Apelido fixo de cada aparelho (guardado aqui no servidor). Na primeira vez recebe um nome de desbravador."""
    r = con().execute("SELECT name FROM nicks WHERE client=?", (client,)).fetchone()
    if r:
        return r["name"]
    import random
    while True:
        name = f"Desbravador-{random.randint(100, 999)}"
        try:
            con().execute("INSERT INTO nicks VALUES(?,?)", (client, name)); con().commit()
            return name
        except Exception:  # nome já usado por outro aparelho: sorteia outro
            continue


async def nick_get(request):
    return JSONResponse({"name": nick_for(_client(request))})


async def nick_set(request):
    name = " ".join(str((await request.json()).get("name", "")).split())[:30]
    if len(name) < 2:
        raise HTTPException(400, "O apelido precisa ter pelo menos 2 letras")
    client = _client(request)
    other = con().execute("SELECT client FROM nicks WHERE name=? COLLATE NOCASE", (name,)).fetchone()
    if other and other["client"] != client:
        raise HTTPException(409, "Esse apelido já é de outro aparelho")
    con().execute("INSERT OR REPLACE INTO nicks VALUES(?,?)", (client, name)); con().commit()
    return JSONResponse({"name": name})


# ---------- sala local ----------
def _room_add(name, text, client):
    c = con()
    c.execute("INSERT INTO room(ts,name,text,client) VALUES(?,?,?,?)", (time.time(), name, text, client))
    c.execute("DELETE FROM room WHERE id <= (SELECT MAX(id) FROM room) - ?", (ROOM_KEEP,))
    c.commit()


def _station_name():
    return config.load().get("mesh_name") or "S.S.D."


async def room_send(request):
    b = await request.json()
    client = _client(request)
    text = str(b.get("text", ""))[:1000].strip()
    if text:
        name = nick_for(client)
        _room_add(name, text, client)
        if _rns["state"] == "on" and _rns["room_dest"]:  # leva a mensagem às outras estações S.S.D. da malha
            threading.Thread(target=_room_to_mesh, args=(name, text), daemon=True).start()
    return JSONResponse({"ok": True})


async def room_poll(request):
    after = int(request.query_params.get("after", 0))
    rows = con().execute("SELECT id,ts,name,text,client FROM room WHERE id>? ORDER BY id DESC LIMIT 100", (after,)).fetchall()
    me = _client(request)
    return JSONResponse([{"id": r["id"], "ts": r["ts"], "name": r["name"], "text": r["text"], "mine": r["client"] == me,
                          "system": r["client"] == "system", "mesh": (r["client"] or "").startswith("mesh")}
                         for r in reversed(rows)])


async def room_clear(request):
    """Apaga a sala (só o computador do S.S.D.). Fica um aviso no lugar, com id maior que todos os anteriores,
    para que os aparelhos abertos percebam a limpeza e não se percam na numeração."""
    from ..access import is_local
    if not is_local(request):
        raise HTTPException(403, "Só o computador do S.S.D. pode limpar a sala")
    c = con()
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM room").fetchone()[0]
    c.execute("DELETE FROM room")
    c.execute("INSERT INTO room(id,ts,name,text,client) VALUES(?,?,?,?,?)", (top + 1, time.time(), "S.S.D.", "A sala foi limpa.", "system"))
    c.commit()
    return JSONResponse({"ok": True})


def stations_list():
    cut = time.time() - STATION_DAYS * 86400
    out = []
    for r in con().execute("SELECT hash, name, seen, net, addr FROM stations WHERE seen > ? ORDER BY seen DESC", (cut,)):
        d = dict(r); d["addr"] = json.loads(d["addr"] or "[]"); out.append(d)
    return out


async def room_info(request):
    from ..access import is_local
    st = [{"name": s["name"], "seen": s["seen"], "net": s["net"]} for s in stations_list()]
    return JSONResponse({"local": is_local(request), "mesh": _rns["state"], "stations": st})


# ---------- internet compartilhada (hotspot Wi-Fi) ----------
async def hotspot_get(request):
    from starlette.concurrency import run_in_threadpool
    from .. import hotspot
    from ..access import is_local
    if not is_local(request):  # celulares só veem se há internet compartilhada por perto
        return JSONResponse({"local": False, "state": _hotspot["state"], "stations": [s for s in stations_list() if s["net"]]})
    out = await run_in_threadpool(hotspot.run, "status")
    _hotspot.update(state=out.get("state", "off"), ssid=out.get("ssid", ""))
    return JSONResponse({"local": True, **out, "stations": [s for s in stations_list() if s["net"]]})


async def hotspot_set(request):
    from starlette.concurrency import run_in_threadpool
    from .. import hotspot
    from ..access import is_local
    if not is_local(request):
        raise HTTPException(403, "Só o computador da estação pode ligar ou desligar o compartilhamento")
    b = await request.json()
    if b.get("ssid") or b.get("password"):
        ssid = " ".join(str(b.get("ssid") or "").split())[:32]
        pw = str(b.get("password") or "")
        if pw and not 8 <= len(pw) <= 63:
            raise HTTPException(400, "A senha do Wi-Fi precisa ter de 8 a 63 caracteres")
        config.update({k: v for k, v in (("hotspot_ssid", ssid), ("hotspot_pass", pw)) if v})
    out = await run_in_threadpool(hotspot.run, "on" if b.get("on") else "off" if "on" in b else "status")
    _hotspot.update(state=out.get("state", "off"), ssid=out.get("ssid", ""))
    _last_room_announce[0] = 0; _announce_room_soon()   # avisa as outras estações já
    return JSONResponse({"local": True, **out})


# ---------- Reticulum / LXMF ----------
NO_DEVICE = "nenhuma-placa-conectada"


def _windows_lan_devices():
    """GUIDs das placas de rede físicas e conectadas (Wi-Fi, cabo). Os adaptadores virtuais do Windows
    (Wi-Fi Direct, Hyper-V, VPN, WAN Miniport, Teredo…) nunca devolvem o eco multicast do AutoInterface,
    e o Reticulum repete o erro "No multicast echoes received" sem parar."""
    import subprocess
    ps = ("Get-NetAdapter | Where-Object { $_.HardwareInterface -and $_.Status -eq 'Up' } | "
          "ForEach-Object { $_.InterfaceGuid }")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                         errors="replace", timeout=20, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return [line.strip() for line in out.splitlines() if line.strip().startswith("{")]


def _tune_auto_interface(rns_dir):
    """No Windows, limita o AutoInterface padrão às placas reais. Só mexe na interface padrão e só se o
    usuário não tiver escolhido as placas à mão (o valor que o S.S.D. escreveu fica guardado em auto_devices)."""
    if not config.WINDOWS:
        return
    from RNS.vendor.configobj import ConfigObj
    cfg_file, mark = rns_dir / "config", rns_dir.parent / "auto_devices"
    if not cfg_file.exists():  # 1ª execução: mesma configuração mínima que o RNS criaria
        cfg_file.write_text("[reticulum]\n  enable_transport = False\n  share_instance = Yes\n\n[logging]\n  loglevel = 4\n\n"
                            "[interfaces]\n  [[Default Interface]]\n    type = AutoInterface\n    enabled = Yes\n", encoding="utf-8")
    c = ConfigObj(str(cfg_file))
    iface = c.get("interfaces", {}).get("Default Interface")
    if not iface or iface.get("type") != "AutoInterface":
        return
    cur = iface.get("devices")
    cur = ",".join(cur) if isinstance(cur, list) else cur
    if cur is not None and cur != (mark.read_text().strip() if mark.exists() else None):
        return  # escolha manual do usuário
    devs = _windows_lan_devices() or [NO_DEVICE]
    iface["devices"] = devs if len(devs) > 1 else devs[0]
    c.write()
    mark.write_text(",".join(devs))


def _quiet_repeated_logs(RNS, every=1800):
    """O RNS repete o mesmo erro a cada poucos segundos (ex.: firewall bloqueando o multicast).
    Mostra cada mensagem igual no máximo uma vez a cada 30 minutos."""
    if getattr(RNS.log, "_ssd", False):
        return
    orig, seen = RNS.log, {}

    def log(msg, level=3, *a, **k):
        key, now = str(msg), time.time()
        if now - seen.get(key, 0) < every:
            return
        seen[key] = now
        if len(seen) > 500:
            seen.clear()
        return orig(msg, level, *a, **k)
    log._ssd = True
    RNS.log = log


@contextlib.contextmanager
def _no_signal_handlers():
    """RNS.Reticulum e LXMRouter instalam tratadores de Ctrl+C com signal.signal(), o que só é permitido na
    thread principal; como a malha sobe numa thread, isso dava "signal only works in main thread" e a malha
    nunca ligava. Além disso, esses tratadores tomariam o Ctrl+C do servidor. Aqui eles são ignorados."""
    orig = signal.signal
    signal.signal = lambda *a, **k: None
    try:
        yield
    finally:
        signal.signal = orig


def start_reticulum():
    try:
        import LXMF
        import RNS
    except ImportError:
        from .. import hints
        _rns.update(state="missing", error=f"Instale: {hints.pip('rns lxmf')}"); return
    try:
        _quiet_repeated_logs(RNS)
        d = config.DIRS["mesh"]
        (d / "rns").mkdir(exist_ok=True)
        try:
            _tune_auto_interface(d / "rns")
        except Exception as e:  # noqa — sem isso a malha ainda funciona, só com o aviso de multicast
            __import__("logging").getLogger("ssd.malha").warning("Malha: não foi possível escolher as placas de rede: %s", e)
        with _no_signal_handlers():
            _rns["ret"] = RNS.Reticulum(configdir=str(d / "rns"), loglevel=RNS.LOG_ERROR)
        idf = d / "identity"
        identity = RNS.Identity.from_file(str(idf)) if idf.exists() else RNS.Identity()
        if not idf.exists():
            identity.to_file(str(idf))
        with _no_signal_handlers():
            router = LXMF.LXMRouter(identity=identity, storagepath=str(d / "lxmf"))
        name = config.load().get("mesh_name") or "S.S.D."
        dest = router.register_delivery_identity(identity, display_name=name)

        def on_msg(m):
            con().execute("INSERT INTO msgs(ts,peer,outgoing,text) VALUES(?,?,0,?)",
                          (time.time(), RNS.hexrep(m.source_hash, False), m.content_as_string())); con().commit()
        router.register_delivery_callback(on_msg)

        class Handler:
            aspect_filter = "lxmf.delivery"
            def received_announce(self, destination_hash, announced_identity, app_data):
                nm = LXMF.display_name_from_app_data(app_data) or "?"
                h = RNS.hexrep(destination_hash, False)
                con().execute("INSERT OR REPLACE INTO peers VALUES(?,?,?)", (h, nm, time.time())); con().commit()
        RNS.Transport.register_announce_handler(Handler())

        # sala pela malha: destino próprio "ssd.sala", só entre estações S.S.D. (não incomoda outros apps LXMF)
        room = RNS.Destination(identity, RNS.Destination.IN, RNS.Destination.SINGLE, "ssd", "sala")
        room.set_packet_callback(_room_from_mesh)

        class RoomAnnounce:
            aspect_filter = "ssd.sala"
            def received_announce(self, destination_hash, announced_identity, app_data):
                nm, net, addr = _parse_announce(app_data)
                h = RNS.hexrep(destination_hash, False)
                new = con().execute("SELECT 1 FROM stations WHERE hash=?", (h,)).fetchone() is None
                con().execute("INSERT OR REPLACE INTO stations(hash,name,seen,net,addr) VALUES(?,?,?,?,?)",
                              (h, nm, time.time(), net, json.dumps(addr)))
                if new:  # estação nova: responde logo com o próprio anúncio, para ela também nos conhecer
                    _announce_room_soon()
        RNS.Transport.register_announce_handler(RoomAnnounce())
        _rns.update(router=router, dest=dest, room_dest=room, state="on", error="")

        def announcer():
            while _rns["state"] == "on":
                try:
                    router.announce(dest.hash)
                    room.announce(app_data=_announce_data())
                except Exception: pass
                time.sleep(600)
        threading.Thread(target=announcer, daemon=True).start()
    except Exception as e:  # noqa
        _rns.update(state="error", error=str(e))


_last_room_announce = [0.0]
_hotspot = {"state": "off", "ssid": ""}


def _announce_data():
    """O que esta estação conta às outras: nome, rede Wi-Fi com internet (se estiver compartilhando) e
    endereços na rede local (para sincronizar). Estações antigas mandavam só o nome, em texto."""
    from .system import lan_ips
    cfg = config.load()
    d = {"n": _station_name()[:40], "p": cfg.get("port", 8765)}
    if _hotspot["state"] == "on":
        d["w"] = _hotspot["ssid"][:32]
    try:
        d["a"] = lan_ips()[:3] if cfg.get("host") != "127.0.0.1" else []
    except Exception:
        d["a"] = []
    return json.dumps(d, separators=(",", ":")).encode("utf-8")


def _parse_announce(app_data):
    raw = (app_data or b"").decode("utf-8", "replace")
    try:
        d = json.loads(raw)
        if isinstance(d, dict):
            port = int(d.get("p") or 8765)
            addr = [f"http://{a}:{port}" for a in d.get("a", []) if isinstance(a, str) and len(a) < 46][:3]
            return str(d.get("n") or "S.S.D.")[:40], (str(d["w"])[:32] if d.get("w") else None), addr
    except (ValueError, TypeError):
        pass
    return raw[:40] or "S.S.D.", None, []


def _announce_room_soon():
    if time.time() - _last_room_announce[0] < 30:
        return
    _last_room_announce[0] = time.time()

    def go():
        try:
            if _rns["room_dest"]:
                _rns["room_dest"].announce(app_data=_announce_data())
        except Exception:
            pass
    threading.Timer(2 + __import__("random").random() * 3, go).start()


def _room_payload(name, text, mdu):
    """Mensagem da sala num pacote só (cabe em LoRa); textos longos são encurtados."""
    for cut in range(len(text), -1, -50):
        data = json.dumps({"n": name, "s": _station_name(), "t": text[:cut] + ("…" if cut < len(text) else "")},
                          ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(data) <= mdu:
            return data
    return None


def _room_to_mesh(name, text):
    import RNS
    data = _room_payload(name, text, RNS.Packet.ENCRYPTED_MDU)
    me = RNS.hexrep(_rns["room_dest"].hash, False) if _rns["room_dest"] else ""
    cut = time.time() - STATION_DAYS * 86400
    for r in con().execute("SELECT hash FROM stations WHERE seen > ?", (cut,)).fetchall():
        if r["hash"] == me or not data:
            continue
        try:
            h = bytes.fromhex(r["hash"])
            ident = RNS.Identity.recall(h)
            if ident is None:
                RNS.Transport.request_path(h); continue
            out = RNS.Destination(ident, RNS.Destination.OUT, RNS.Destination.SINGLE, "ssd", "sala")
            RNS.Packet(out, data).send()
        except Exception as e:  # noqa — uma estação fora do ar não impede as outras
            __import__("logging").getLogger("ssd.malha").info("Sala: não foi possível enviar para %s: %s", r["hash"][:8], e)


def _room_from_mesh(data, packet=None):
    try:
        j = json.loads(bytes(data).decode("utf-8"))
        name, station, text = str(j.get("n", "?"))[:30], str(j.get("s", "S.S.D."))[:40], str(j.get("t", ""))[:1000].strip()
    except (ValueError, AttributeError):
        return
    if text:
        _room_add(f"{name} · {station}", text, "mesh")


def _send(to_hex, text):
    import LXMF
    import RNS
    h = bytes.fromhex(to_hex)
    ident = RNS.Identity.recall(h)
    if ident is None:
        RNS.Transport.request_path(h)
        raise HTTPException(409, "Caminho até o destino ainda desconhecido; tente novamente em alguns segundos")
    d = RNS.Destination(ident, RNS.Destination.OUT, RNS.Destination.SINGLE, "lxmf", "delivery")
    m = LXMF.LXMessage(d, _rns["dest"], text, desired_method=LXMF.LXMessage.DIRECT)
    m.try_propagation_on_fail = False
    _rns["router"].handle_outbound(m)
    con().execute("INSERT INTO msgs(ts,peer,outgoing,text) VALUES(?,?,1,?)", (time.time(), to_hex, text)); con().commit()


async def mesh_status(request):
    ifaces = []
    if _rns["state"] == "on":
        import RNS
        ifaces = [{"name": str(i), "online": bool(getattr(i, "online", True))} for i in RNS.Transport.interfaces]
    me = None
    if _rns["dest"]:
        import RNS
        me = RNS.hexrep(_rns["dest"].hash, False)
    return JSONResponse({"state": _rns["state"], "error": _rns["error"], "me": me, "interfaces": ifaces,
                         "config_dir": str(config.DIRS["mesh"] / "rns")})


async def mesh_enable(request):
    b = await request.json()
    config.update({"mesh_enabled": bool(b.get("enabled"))})
    if b.get("enabled") and _rns["state"] in ("off", "error", "missing"):  # "stopped": só reiniciando
        threading.Thread(target=start_reticulum, daemon=True).start()
    if not b.get("enabled") and _rns["state"] == "on":
        stop_reticulum()
    return JSONResponse({"ok": True, "state": _rns["state"]})


def stop_reticulum():
    """Desliga a malha agora: fecha as interfaces (Wi-Fi/cabo/rádio) e para de anunciar este nó.
    O Reticulum não pode ser iniciado duas vezes no mesmo processo: para religar, é preciso reiniciar o S.S.D."""
    try:
        import RNS
        RNS.Reticulum.exit_handler()
    except Exception as e:  # noqa
        _rns["error"] = str(e)
    _rns.update(state="stopped", router=None, dest=None, room_dest=None)


async def mesh_peers(request):
    rows = con().execute("SELECT hash,name,seen FROM peers ORDER BY seen DESC").fetchall()
    return JSONResponse([dict(r) for r in rows])


async def mesh_send(request):
    if _rns["state"] != "on":
        raise HTTPException(409, "Malha desativada")
    b = await request.json()
    _send(b["to"], str(b["text"])[:2000])
    return JSONResponse({"ok": True})


async def mesh_inbox(request):
    peer = request.query_params.get("peer")
    rows = con().execute("SELECT id,ts,peer,outgoing,text FROM msgs WHERE peer=? ORDER BY id DESC LIMIT 200", (peer,)).fetchall()
    return JSONResponse([dict(r) for r in reversed(rows)])


async def stations_route(request):
    return JSONResponse(stations_list())


def _hotspot_check():
    """O Windows mantém o Hotspot Móvel ligado entre reinícios: descobre o estado para já anunciar certo."""
    try:
        from .. import hotspot
        out = hotspot.run("status")
        _hotspot.update(state=out.get("state", "off"), ssid=out.get("ssid", ""))
    except Exception as e:  # noqa
        __import__("logging").getLogger("ssd.internet").debug("hotspot: %s", e)


def startup():
    threading.Thread(target=_hotspot_check, daemon=True).start()
    if config.load()["mesh_enabled"]:
        threading.Thread(target=start_reticulum, daemon=True).start()


def info():
    return {"state": _rns["state"]}


def routes():
    return [Route("/room/send", room_send, methods=["POST"]), Route("/room/poll", room_poll),
            Route("/room/clear", room_clear, methods=["POST"]), Route("/room/info", room_info),
            Route("/hotspot", hotspot_get), Route("/hotspot", hotspot_set, methods=["POST"]),
            Route("/stations", stations_route),
            Route("/nick", nick_get), Route("/nick", nick_set, methods=["POST"]),
            Route("/status", mesh_status), Route("/enable", mesh_enable, methods=["POST"]),
            Route("/peers", mesh_peers), Route("/send", mesh_send, methods=["POST"]), Route("/inbox", mesh_inbox)]
