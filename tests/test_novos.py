"""Testes das partes novas: identidade assinada, sala (limite, limpeza, malha) e downloads em paralelo."""
import http.server
import os
import pathlib
import sys
import tempfile
import threading

os.environ.setdefault("SSD_DATA", tempfile.mkdtemp())
os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

import pytest  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from ssd import ident, net  # noqa: E402
from ssd.app import create_app  # noqa: E402
from ssd.modules import mesh  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return create_app()


def phone(app, ip="192.168.0.50", **kw):
    """Um aparelho da rede (não o próprio computador do S.S.D.)."""
    return TestClient(app, client=(ip, 40000), **kw)


# ---------- identidade ----------
def test_cookie_assinado_e_apelido_fixo(app):
    with phone(app) as c:
        r = c.get("/api/mesh/nick", headers={"X-SSD-Client": "idantigo123"})
        assert "ssd_id" in r.cookies
        nick = r.json()["name"]
        assert c.get("/api/mesh/nick").json()["name"] == nick          # o cookie basta, sem o cabeçalho
    with phone(app) as c2:                                             # outro aparelho copia o id antigo
        assert c2.get("/api/mesh/nick", headers={"X-SSD-Client": "idantigo123"}).json()["name"] != nick


def test_cookie_falso_e_recusado(app):
    with phone(app, cookies={"ssd_id": "alguem.0000000000000000000000000000abcd"}) as c:
        assert ident.verify("alguem.0000000000000000000000000000abcd") is None
        r = c.get("/api/mesh/nick", headers={"X-SSD-Client": "novoaparelho1"})
        assert r.cookies["ssd_id"].startswith("novoaparelho1.")


def test_mensagem_marcada_como_minha_so_para_o_dono(app):
    with phone(app, ip="192.168.0.61") as a, phone(app, ip="192.168.0.62") as b:
        a.get("/api/mesh/nick", headers={"X-SSD-Client": "aparelhoAAA"})
        b.get("/api/mesh/nick", headers={"X-SSD-Client": "aparelhoBBB"})
        a.post("/api/mesh/room/send", json={"text": "teste dono"})
        ma = [m for m in a.get("/api/mesh/room/poll").json() if m["text"] == "teste dono"][0]
        mb = [m for m in b.get("/api/mesh/room/poll").json() if m["text"] == "teste dono"][0]
        assert ma["mine"] and not mb["mine"]


def test_computador_principal_tem_id_fixo(app):
    with TestClient(app) as c:     # "testclient" conta como o próprio computador
        n1 = c.get("/api/mesh/nick", headers={"X-SSD-Client": "qualquer1"}).json()["name"]
    with TestClient(app) as c:
        assert c.get("/api/mesh/nick", headers={"X-SSD-Client": "outro2222"}).json()["name"] == n1


# ---------- sala ----------
def test_sala_guarda_so_as_ultimas(app, monkeypatch):
    monkeypatch.setattr(mesh, "ROOM_KEEP", 5)
    with TestClient(app) as c:
        for i in range(12):
            c.post("/api/mesh/room/send", json={"text": f"m{i}"})
        assert mesh.con().execute("SELECT COUNT(*) FROM room").fetchone()[0] == 5
        assert c.get("/api/mesh/room/poll").json()[-1]["text"] == "m11"


def test_limpar_sala(app):
    with TestClient(app) as c, phone(app) as p:
        c.post("/api/mesh/room/send", json={"text": "antes"})
        last = c.get("/api/mesh/room/poll").json()[-1]["id"]
        assert p.post("/api/mesh/room/clear", json={}).status_code == 403   # celular não pode
        assert c.post("/api/mesh/room/clear", json={}).status_code == 200
        news = c.get(f"/api/mesh/room/poll?after={last}").json()             # quem estava aberto vê o aviso
        assert len(news) == 1 and news[0]["system"]
        c.post("/api/mesh/room/send", json={"text": "depois"})
        assert c.get(f"/api/mesh/room/poll?after={last}").json()[-1]["text"] == "depois"
        assert c.get("/api/mesh/room/info").json()["local"] is True


def test_sala_recebe_da_malha(app):
    payload = mesh._room_payload("Ana", "olá da outra estação", 383)
    mesh._room_from_mesh(payload)
    mesh._room_from_mesh(b"lixo")                       # pacote estranho é ignorado
    with TestClient(app) as c:
        m = c.get("/api/mesh/room/poll").json()[-1]
        assert m["mesh"] and m["text"] == "olá da outra estação" and m["name"].startswith("Ana · ")


def test_pacote_da_sala_cabe_no_lora():
    data = mesh._room_payload("Ana", "x" * 1000, 383)
    assert len(data) <= 383 and data.decode().endswith('…"}')


# ---------- downloads ----------
@pytest.fixture(scope="module")
def servidor():
    """Servidor HTTP local que aceita pedaços (Range), como os espelhos de verdade."""
    root = pathlib.Path(tempfile.mkdtemp())
    (root / "grande.bin").write_bytes(os.urandom(40 << 20))

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(s, *a, **k): super().__init__(*a, directory=str(root), **k)
        def log_message(s, *a): pass
        def send_head(s):
            rng = s.headers.get("Range")
            if not rng:
                return super().send_head()
            f = open(root / s.path.lstrip("/"), "rb"); size = os.fstat(f.fileno()).st_size
            a, _, b = rng.split("=")[1].partition("-"); a, b = int(a), int(b) if b else size - 1
            s.send_response(206); s.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            s.send_header("Content-Length", str(b - a + 1)); s.end_headers()
            import io, time; time.sleep(1.2)       # servidor "lento": dá tempo de cancelar no meio
            f.seek(a); return io.BytesIO(f.read(b - a + 1))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/grande.bin", (root / "grande.bin").read_bytes()
    srv.shutdown()


def test_download_em_paralelo_retoma(servidor, tmp_path):
    url, data = servidor
    dest = tmp_path / "x.bin"
    calls = {"n": 0}
    def cancel():
        calls["n"] += 1
        return calls["n"] == 1                    # para logo no começo
    with pytest.raises(InterruptedError):
        net.download(url, dest, cancel=cancel)
    part = tmp_path / "x.bin.part"
    assert part.exists() and net.partial_total(part) == len(data)
    net.download(url, dest)                       # continua de onde parou
    assert dest.read_bytes() == data and not part.exists()


def test_download_aproveita_parcial_antigo(servidor, tmp_path):
    url, data = servidor
    (tmp_path / "y.bin.part").write_bytes(data[:7_000_000])   # parcial de uma conexão só (versão anterior)
    net.download(url, tmp_path / "y.bin")
    assert (tmp_path / "y.bin").read_bytes() == data


# ---------- MDA Wiki ----------
def test_mda_limpa_html_e_reescreve_links():
    from ssd.modules import mda
    html, imgs, links, text = mda.clean('<p onclick="x()">Oi <a href="https://mda.wiki.br/Especialidade-de-Nos">nós</a>'
                                        '<a href="javascript:alert(1)">mau</a><script>alert(1)</script>'
                                        '<img src="https://api.mda.wiki.br/media/articles/abc.png" onerror="x()">'
                                        '<img src="https://outro.site/x.png"><template class="mda-code">EN-070</template></p>')
    assert "script" not in html and "onclick" not in html and "onerror" not in html and "javascript" not in html
    assert 'href="#/mda/Especialidade-de-Nos"' in html and links == ["Especialidade-de-Nos"]
    assert imgs == [("https://api.mda.wiki.br/media/articles/abc.png", "articles_abc.png")]
    assert "outro.site" not in html and "EN-070" not in text


def test_mda_online_salva_e_le_offline(app, monkeypatch):
    from ssd.modules import mda
    fake = {"data": {"slug": "Especialidade-de-Teste", "title": "Especialidade de Teste", "html": "<p>Acender fogueira</p>",
                     "image": None, "categories": [], "related_pages": [], "category_members": [], "redirect_slug": None}}
    monkeypatch.setattr(mda, "_api", lambda path, timeout=10: fake)
    monkeypatch.setattr(mda, "_save_media", lambda imgs: None)
    with TestClient(app) as c:
        assert c.get("/api/mda/page?slug=Especialidade-de-Teste").json()["source"] == "online"
        def off(*a, **k): raise OSError("sem internet")
        monkeypatch.setattr(mda, "_api", off)
        p = c.get("/api/mda/page?slug=Especialidade-de-Teste").json()
        assert p["source"] == "offline" and "fogueira" in p["html"]
        r = c.get("/api/mda/search?q=fogueira").json()
        assert not r["online"] and r["items"][0]["slug"] == "Especialidade-de-Teste"
        assert c.get("/api/mda/page?slug=Nao-Salva").status_code == 503


def test_mda_assistente_e_excluir_varias(app, monkeypatch):
    from ssd.modules import ai, mda
    def fake(slug):
        return {"data": {"slug": slug, "title": slug.replace("-", " "), "html": f"<p>Para a {slug} acenda a fogueira com gravetos secos.</p><p>Outro parágrafo.</p>",
                         "image": None, "categories": [{"slug": "X", "title": "Estudos da Natureza"}], "related_pages": [], "category_members": [], "redirect_slug": None}}
    monkeypatch.setattr(mda, "_api", lambda path, timeout=10: fake(path.split("/")[-1]))
    monkeypatch.setattr(mda, "_save_media", lambda imgs: None)
    with TestClient(app) as c:
        for s in ("Especialidade-de-Fogueiras", "Especialidade-de-Acampamento"):
            c.get("/api/mda/page?slug=" + s)
        msgs, src = ai.build_messages([{"role": "user", "content": "como acender fogueira com gravetos?"}])
        assert "[MDA Wiki: Especialidade de Fogueiras]" in msgs[0]["content"] and any(x["slug"].startswith("mda:") for x in src)
        sysm, src = ai._article_system("mda:Especialidade-de-Fogueiras")
        assert "página do MDA Wiki" in sysm["content"] and "gravetos" in sysm["content"]
        s = c.get("/api/mda/saved").json()
        assert {"Estudos da Natureza"} <= set(s["pages"][0]["categories"])
        assert c.post("/api/mda/delete", json={"slugs": ["Especialidade-de-Fogueiras", "Especialidade-de-Acampamento"]}).json()["deleted"] == 2
        left = {p["slug"] for p in c.get("/api/mda/saved").json()["pages"]}
        assert not left & {"Especialidade-de-Fogueiras", "Especialidade-de-Acampamento"}


# ---------- mapas próprios ----------
def test_mapas_proprios(app):
    png = (b"\x89PNG\r\n\x1a\n" + b"\x00" * 100)
    with TestClient(app) as c:
        assert c.post("/api/maps/custom/upload", content=b"%PDF-1.4", headers={"Content-Type": "application/pdf"}).status_code == 400
        assert c.post("/api/maps/custom/upload", content=b"nada", headers={"Content-Type": "image/png"}).status_code == 400
        m = c.post("/api/maps/custom/upload", content=png, headers={"Content-Type": "image/png", "X-Name": "Trilha%20do%20Pico",
                                                                    "X-Width": "800", "X-Height": "600"}).json()
        assert m["name"] == "Trilha do Pico" and m["corners"] is None
        assert c.get("/api/maps/custom/img/" + m["file"]).content == png
        corners = [[-49.3, -25.4], [-49.2, -25.4], [-49.2, -25.5], [-49.3, -25.5]]
        m2 = c.post("/api/maps/custom/update", json={"id": m["id"], "corners": corners, "opacity": 5}).json()
        assert m2["corners"] == corners and m2["opacity"] == 1.0
        assert c.post("/api/maps/custom/update", json={"id": m["id"], "corners": [[0, 0]]}).status_code == 400
        assert c.post("/api/maps/custom/update", json={"id": "../../x", "name": "a"}).status_code == 400
        assert [x["id"] for x in c.get("/api/maps/custom").json()] == [m["id"]]
        assert c.post("/api/maps/custom/delete", json={"id": m["id"]}).json()["ok"]
        assert c.get("/api/maps/custom").json() == [] and c.get("/api/maps/custom/img/" + m["file"]).status_code == 404


# ---------- internet compartilhada ----------
def test_anuncio_da_estacao_leva_wifi_sem_senha(monkeypatch):
    monkeypatch.setitem(mesh._hotspot, "state", "on")
    monkeypatch.setitem(mesh._hotspot, "ssid", "SSD-Base")
    raw = mesh._announce_data()
    assert len(raw) < 300 and b"senha" not in raw
    name, wifi, addr = mesh._parse_announce(raw)
    assert wifi == "SSD-Base" and all(a.startswith("http://") for a in addr)
    assert mesh._parse_announce("Estação velha".encode()) == ("Estação velha", None, [])   # formato antigo
    monkeypatch.setitem(mesh._hotspot, "state", "off")
    assert mesh._parse_announce(mesh._announce_data())[1] is None


def test_hotspot_so_o_computador_liga(app, monkeypatch):
    from ssd import hotspot
    calls = []
    monkeypatch.setattr(hotspot, "run", lambda a: calls.append(a) or {"state": "on" if a == "on" else "off", "ssid": "SSD-X",
                                                                        "password": "segredo123", "internet": True, "capable": True})
    with phone(app) as c:
        assert c.post("/api/mesh/hotspot", json={"on": True}).status_code == 403
        r = c.get("/api/mesh/hotspot").json()
        assert "password" not in r and not r["local"]
    with TestClient(app) as c:
        assert c.post("/api/mesh/hotspot", json={"on": True, "password": "curta"}).status_code == 400
        r = c.post("/api/mesh/hotspot", json={"on": True, "ssid": "Minha Rede", "password": "segredo123"}).json()
        assert r["state"] == "on" and calls[-1] == "on"
    from ssd import config
    assert config.load()["hotspot_ssid"] == "Minha Rede"
    monkeypatch.setitem(mesh._hotspot, "state", "off")


def test_download_descarta_parcial_de_outra_versao(servidor, tmp_path):
    """O arquivo mudou no servidor (a Geofabrik troca o -latest todo dia): o parcial antigo não pode ser reaproveitado."""
    import json
    url, data = servidor
    part = tmp_path / "z.bin.part"
    part.write_bytes(b"\0" * (len(data) - 123))   # parcial em pedaços de um arquivo de outro tamanho
    (tmp_path / "z.bin.part.json").write_text(json.dumps({"total": len(data) - 123, "segs": [[0, len(data) - 123, len(data) - 123]]}))
    net.download(url, tmp_path / "z.bin")
    assert (tmp_path / "z.bin").read_bytes() == data
