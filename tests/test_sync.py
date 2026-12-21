"""Sincronizar estações: uma estação de verdade (outro processo, outra pasta de dados) e esta copiando dela."""
import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("SSD_DATA", tempfile.mkdtemp())
os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp())
ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from ssd import config  # noqa: E402
from ssd.app import create_app  # noqa: E402
from ssd.modules import custommaps, mda, sync  # noqa: E402

PREP = r"""
import json, os, pathlib
from ssd import config
from ssd.modules import mda
config.ensure(); config.update({"sync_share": True, "mesh_name": "Base Alfa"})
(config.DIRS["maps"] / "regiao.pmtiles").write_bytes(os.urandom(3_000_000))
cm = config.DIRS["maps"] / "personalizados"; cm.mkdir(parents=True, exist_ok=True)
(cm / "abcdefgh12.png").write_bytes(b"\x89PNG" + os.urandom(5000))
(cm / "abcdefgh12.json").write_text(json.dumps({"id": "abcdefgh12", "file": "abcdefgh12.png", "name": "Trilha", "width": 10, "height": 10}))
g = config.DIRS["guides"] / "livro-teste"; g.mkdir(parents=True, exist_ok=True)
(g / "p001.md").write_text("---\ntitle: Livro de teste — pág. 1\ncategory: livro\n---\nTexto da página.", encoding="utf-8")
mda.MEDIA.mkdir(parents=True, exist_ok=True); (mda.MEDIA / "foto.jpg").write_bytes(b"jpg")
mda.store_copy({"slug": "Nós", "title": "Nós e amarras", "html": '<p>Nó <img src="/api/mda/media/foto.jpg"><script>x()</script></p>', "text": "Nó", "meta": "{}", "saved": 1})
"""


@pytest.fixture(scope="module")
def base():
    data, conf = tempfile.mkdtemp(), tempfile.mkdtemp()
    env = {**os.environ, "SSD_DATA": data, "XDG_CONFIG_HOME": conf, "PYTHONPATH": str(ROOT)}
    subprocess.run([sys.executable, "-c", PREP], env=env, check=True, cwd=ROOT)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    p = subprocess.Popen([sys.executable, "-c", f"import uvicorn; from ssd.app import create_app; uvicorn.run(create_app(), host='127.0.0.1', port={port}, log_level='warning')"],
                         env=env, cwd=ROOT)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError:
            time.sleep(0.1)
    yield f"127.0.0.1:{port}"
    p.terminate(); p.wait(10)


def test_endereco():
    assert sync.normalize("192.168.0.5") == f"http://192.168.0.5:{config.load()['port']}"
    assert sync.normalize("http://10.0.0.2:9000/") == "http://10.0.0.2:9000"


def test_copia_o_que_falta(base):
    url, cat = sync.remote_catalog([base])
    assert cat["name"] == "Base Alfa"
    items = sync.compare(cat["items"])
    assert {i["id"] for i in items if i["state"] == "falta"} >= {"mapa/regiao.pmtiles", "proprio/abcdefgh12", "guia/livro-teste", "mda/Nós"}
    msgs = []
    sync.pull(lambda d=None, t=None, msg=None: msgs.append(msg), url, [i for i in items if i["state"] == "falta"])
    assert (config.DIRS["maps"] / "regiao.pmtiles").stat().st_size == 3_000_000
    assert json.loads((custommaps.DIR / "abcdefgh12.json").read_text())["name"] == "Trilha"
    assert (config.DIRS["guides"] / "livro-teste" / "p001.md").exists()
    row = mda.con().execute("SELECT html FROM pages WHERE slug='Nós'").fetchone()
    assert "/api/mda/media/foto.jpg" in row["html"] and "script" not in row["html"]
    assert (mda.MEDIA / "foto.jpg").exists()
    assert msgs[-1].startswith("Pronto")
    assert all(i["state"] == "tem" for i in sync.compare(sync.remote_catalog([base])[1]["items"]))


def test_seguranca(base):
    app = create_app()
    phone = TestClient(app, client=("192.168.0.77", 4000))
    assert phone.post("/api/sync/pull", json={"url": base, "ids": ["x"]}).status_code == 403
    assert phone.post("/api/sync/compare", json={"url": base}).status_code == 403
    assert phone.get("/api/sync/catalog").status_code == 403          # esta estação não liberou
    config.update({"sync_share": True})
    try:
        assert phone.get("/api/sync/catalog").status_code == 200
        for k, p in [("mapa", "../config.json"), ("guia", "../segredo-aparelhos"), ("wiki", "x.zim.part"), ("mapa", "/etc/passwd"), ("nada", "a")]:
            assert phone.get("/api/sync/file", params={"k": k, "p": p}).status_code in (400, 404), (k, p)
    finally:
        config.update({"sync_share": False})
