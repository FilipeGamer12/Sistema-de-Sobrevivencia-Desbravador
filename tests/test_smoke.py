"""Teste de fumaça: sobe o app em memória e exercita as rotas principais."""
import os, sys, tempfile, time, pathlib
os.environ.setdefault("SSD_DATA", tempfile.mkdtemp())
os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from starlette.testclient import TestClient
from ssd.app import create_app
from ssd.modules import bible
TD = os.environ.get("SSD_TESTDATA", "/tmp")


def tiny_pdf(text):
    """PDF mínimo de uma página (para testar a importação sem bibliotecas extras)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


def make_zim(path):
    from libzim.writer import Creator, Item, StringProvider, Hint
    class It(Item):
        def __init__(s, p, t, c): super().__init__(); s.p, s.t, s.c = p, t, c
        def get_path(s): return s.p
        def get_title(s): return s.t
        def get_mimetype(s): return "text/html"
        def get_contentprovider(s): return StringProvider(s.c)
        def get_hints(s): return {Hint.FRONT_ARTICLE: True}
    with Creator(str(path)).config_indexing(True, "por") as c:
        c.set_mainpath("Brasil")
        c.add_item(It("Brasil", "Brasil", "<html><body><p>O Brasil é um país. <a href='Curitiba'>Curitiba</a></p></body></html>"))
        c.add_item(It("Curitiba", "Curitiba", "<html><body><p>Curitiba é a capital do Paraná.</p></body></html>"))
        for k, v in {"Title": "Wikipédia teste", "Language": "por", "Creator": "x", "Publisher": "x", "Date": "2026-01-01",
                     "Description": "t", "Name": "t"}.items():
            c.add_metadata(k, v)


def wait(c, url, key=None):
    for _ in range(150):
        st = c.get(url).json()
        st = st if key is None else key(st)
        if st.get("state") != "running": return st
        time.sleep(0.2)
    return st

def test_all():
    with TestClient(create_app()) as c:
        mods = {m["id"]: m for m in c.get("/api/modules").json()}
        assert set(mods) == {"system", "guides", "bible", "wiki", "mda", "maps", "gps", "ai", "mesh", "sync"}, mods
        assert mods["guides"]["count"] >= 10
        r = c.get("/api/guides/search?q=cobra").json(); assert any("peconhentos" in x["slug"] for x in r), r
        r = c.get("/api/guides/search?q=ressuscitacao+cardiaca"); assert r.status_code == 200
        assert c.get("/api/guides/get?slug=rcp").json()["title"]
        assert c.get("/api/guides/get?slug=nao-existe").status_code == 404
        # i18n, system
        assert c.get("/api/system/i18n").json()["nav.guides"] == "Guias"
        assert c.get("/api/system/info").json()["hardware"]["total_mb"] > 0
        # bíblia (dados locais, sem rede)
        acf, bl = os.path.join(TD, "acf.json"), os.path.join(TD, "bl.tgz")
        if os.path.exists(acf) and os.path.exists(bl):
            bible._download = lambda url, progress: open(acf if url.endswith(".json") else bl, "rb").read()
            for vid in ("acf", "blivre"):
                assert c.post("/api/bible/install", json={"id": vid}).json()["started"]
                for _ in range(100):
                    st = c.get("/api/bible/versions").json()["tasks"][vid]
                    if st["state"] != "running": break
                    time.sleep(0.2)
                assert st["state"] == "done", st
            ch = c.get("/api/bible/chapter?version=blivre&book=43&chapter=3").json()
            assert ch["verses"][15]["text"].startswith("Porque Deus amou"), ch["verses"][15]
            assert c.get("/api/bible/search?version=acf&q=Jo+3:16").json()["kind"] == "ref"
            r = c.get("/api/bible/search?version=acf&q=amou+mundo").json(); assert r["results"]
            assert len(c.get("/api/bible/compare?book=43&chapter=3&verse=16").json()) == 2
        # gravuras de Doré (download simulado)
        orig = bible.net.get
        bible.net.get = lambda *a, **k: b"\xff\xd8fakejpg"
        assert c.post("/api/bible/install", json={"id": "images"}).json()["started"]
        st = wait(c, "/api/bible/versions", lambda d: d["images"]["task"]); assert st["state"] == "done", st
        bible.net.get = orig
        im = c.get("/api/bible/versions").json()["images"]; assert im["installed"] == im["total"] == 98, im
        if os.path.exists(acf):
            ch = c.get("/api/bible/chapter?version=acf&book=1&chapter=7").json()
            assert ch["images"] == [{"src": "004.jpg", "title": "O dilúvio"}], ch["images"]
            assert c.get("/api/bible/img/004.jpg").status_code == 200
        # importação de PDF pela interface
        if __import__("shutil").which("pdftotext"):
            r = c.post("/api/guides/import", content=tiny_pdf("Water purification by boiling for one full minute kills germs"), headers={"X-Title": "The Book"})
            assert r.json()["started"], r.text
            st = wait(c, "/api/guides/import/status"); assert st["state"] == "done", st
            r = c.get("/api/guides/search?q=purification").json(); assert r and r[0]["slug"].startswith("the-book"), r
            assert any(x["id"] == "livro" for x in c.get("/api/guides/categories").json())
            assert c.post("/api/guides/import", content=b"nao e pdf", headers={"X-Title": "x"}).status_code == 400
        # wikipédia offline
        zdir = pathlib.Path(os.environ["SSD_DATA"]) / "zim"; make_zim(zdir / "teste.zim")
        w = c.get("/api/wiki/status").json(); assert w["installed"][0]["title"] == "Wikipédia teste", w
        r = c.get("/api/wiki/s/teste?q=capital").json(); assert any(x["path"] == "Curitiba" for x in r), r
        r = c.get("/api/wiki/c/teste", follow_redirects=False); assert r.status_code in (302, 307) and r.headers["location"].endswith("/Brasil")
        r = c.get("/api/wiki/c/teste/Curitiba"); assert "Paraná" in r.text and r.headers["content-type"].startswith("text/html")
        assert c.get("/api/wiki/c/teste/NaoExiste").status_code == 404
        assert c.get("/api/wiki/c/../etc").status_code == 404
        assert c.post("/api/wiki/download", json={"url": "file:///etc/passwd", "id": "x"}).status_code == 400
        # gps
        g = c.get("/api/gps/status").json(); assert g["quality"] == "none"
        c.post("/api/gps/fix", json={"source": "browser", "lat": -25.43, "lon": -49.27, "accuracy": 20})
        g = c.get("/api/gps/status").json(); assert g["quality"] == "good" and g["fix"]["lat"] == -25.43
        # mapas: Range request em PMTiles
        d = pathlib.Path(os.environ["SSD_DATA"]) / "maps"; (d / "sul.pmtiles").write_bytes(bytes(range(256)) * 10)
        r = c.get("/api/maps/tiles/sul.pmtiles", headers={"Range": "bytes=10-19"})
        assert r.status_code == 206 and r.content == bytes(range(10, 20)), (r.status_code, r.content)
        regs = c.get("/api/maps/regions").json(); assert [x for x in regs["regions"] if x["id"] == "sul"][0]["installed"]
        # sala local
        c.post("/api/mesh/room/send", json={"name": "ana", "text": "olá"})
        assert c.get("/api/mesh/room/poll").json()[-1]["text"] == "olá"
        # IA sem llama-server
        assert c.get("/api/ai/status").json()["state"] == "stopped"
        assert c.get("/").status_code == 200 and "S.S.D." in c.get("/").text
        assert c.get("/api/system/settings").json()["port"] == 8765
        c.post("/api/system/settings", json={"ai_idle_minutes": 9, "port": 1}); s = c.get("/api/system/settings").json()
        assert s["ai_idle_minutes"] == 9 and s["port"] == 8765
    print("OK")

if __name__ == "__main__":
    test_all()
