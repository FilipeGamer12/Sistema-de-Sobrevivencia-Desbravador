"""Rotas: escolha da região certa, erros em português e montagem que se recupera de arquivo estragado."""
import json
import shutil

import pytest

from ssd.modules import maps


class FakeActor:
    """Imita o valhalla.Actor: o locate não dá erro fora da área, só devolve a lista de ruas vazia."""
    def __init__(self, box):
        self.box = box

    def locate(self, req):
        x0, y0, x1, y1 = self.box
        return [{"edges": [{"id": 1}] if x0 <= p["lon"] <= x1 and y0 <= p["lat"] <= y1 else []} for p in req["locations"]]


@pytest.fixture
def duas_regioes(monkeypatch):
    monkeypatch.setattr(maps, "installed_maps", lambda: [{"id": "sudeste", "routing": True}, {"id": "sul", "routing": True}])
    actors = {"sudeste": FakeActor((-47, -24, -46, -23)), "sul": FakeActor((-50, -26, -49, -25))}
    monkeypatch.setattr(maps, "_actor", lambda rid: actors[rid])
    return actors


def test_rota_usa_a_regiao_que_tem_os_pontos(duas_regioes):
    # antes, a primeira região com rotas (sudeste) era sempre escolhida e a rota no Sul falhava
    a, err = maps.actor_for([[-49.5, -25.5], [-49.2, -25.3]])
    assert a is duas_regioes["sul"] and err is None


def test_rota_entre_regioes_e_longe_de_rua(duas_regioes):
    assert maps.actor_for([[-49.5, -25.5], [-46.5, -23.5]]) == (None, "cross_region")
    assert maps.actor_for([[-49.5, -25.5], [-49.9, -27.5]]) == (None, "far_from_road")
    assert maps.actor_for([[10, 50], [11, 50]]) == (None, "no_routing_data")


def test_erros_do_valhalla_viram_codigos():
    assert maps.route_error_code("No suitable edges near location") == "far_from_road"
    assert maps.route_error_code("Path distance exceeds the max distance limit: 250000 meters") == "too_far"
    assert maps.route_error_code("No path could be found for input") == "no_path"
    assert maps.route_error_code("algo novo") == "route_failed"


def test_mensagem_de_erro_da_montagem():
    assert "corrompido" in maps._build_error(["Parsing ways...", "terminate called after throwing an instance of 'osmium::pbf_error'",
                                              "subprocess.CalledProcessError: Command [...] died with SIGABRT"])
    assert "memória" in maps._build_error(["terminate called after throwing an instance of 'std::bad_alloc'"])


def test_api_de_rota_valida_pedido(monkeypatch):
    from starlette.applications import Starlette
    from starlette.testclient import TestClient
    monkeypatch.setattr(maps, "have_valhalla", lambda: True)
    monkeypatch.setattr(maps, "installed_maps", lambda: [])
    c = TestClient(Starlette(routes=maps.routes()))
    assert c.post("/route", json={"points": [[1, 2]]}).status_code == 400
    assert c.post("/route", json={"points": [[1, 2], [3, 4]], "mode": "aviao"}).status_code == 400
    r = c.post("/route", json={"points": [[1, 2], [3, 4]]})
    assert r.status_code == 404 and r.json()["error"] == "no_routing_data"


def _grade(path, lon0, lat0):
    """Bairro de teste: grade de 10x10 ruas, uma a cada ~100 m."""
    osmium = pytest.importorskip("osmium")
    w = osmium.SimpleWriter(str(path))
    meta = dict(version=1, timestamp="2024-01-01T00:00:00Z", changeset=1, uid=1, user="t")
    ids = {}
    for i in range(10):
        for j in range(10):
            ids[i, j] = len(ids) + 1
            w.add_node(osmium.osm.mutable.Node(id=ids[i, j], location=(lon0 + i * 0.001, lat0 + j * 0.001), **meta))
    for i in range(10):
        w.add_way(osmium.osm.mutable.Way(id=2 * i + 1, nodes=[ids[i, j] for j in range(10)], tags={"highway": "residential"}, **meta))
        w.add_way(osmium.osm.mutable.Way(id=2 * i + 2, nodes=[ids[j, i] for j in range(10)], tags={"highway": "residential"}, **meta))
    w.close()


def test_montagem_e_rota_de_verdade(tmp_path, monkeypatch):
    """Monta duas regiões com o Valhalla de verdade (arquivo estragado na primeira) e calcula rota na segunda.
    Precisa do pyvalhalla e do osmium (pip install osmium); sem eles, é pulado."""
    pytest.importorskip("valhalla")
    pytest.importorskip("osmium")
    from ssd import net
    monkeypatch.setattr(maps, "ROUTING", tmp_path / "routing")
    monkeypatch.setattr(maps, "MAPS", tmp_path / "maps")
    monkeypatch.setattr(maps, "_actors", {})
    maps.ROUTING.mkdir(); maps.MAPS.mkdir()
    for rid, (lon, lat) in {"sudeste": (-46.63, -23.55), "sul": (-49.30, -25.45)}.items():
        _grade(tmp_path / f"{rid}.osm.pbf", lon, lat)
        (maps.MAPS / f"{rid}.pmtiles").write_bytes(b"x")
    baixou = []

    def fake_download(url, dest, **k):
        rid = dest.name.split(".")[0]
        baixou.append(rid)
        shutil.copy(tmp_path / f"{rid}.osm.pbf", dest)
    monkeypatch.setattr(net, "download", fake_download)
    (maps.ROUTING / "sudeste.osm.pbf").write_bytes((tmp_path / "sudeste.osm.pbf").read_bytes()[:300])  # download antigo estragado
    maps.build_routing(lambda *a, **k: None, "sudeste")      # percebe, baixa de novo e monta
    maps.build_routing(lambda *a, **k: None, "sul")
    assert baixou == ["sudeste", "sul"] and all(m["routing"] for m in maps.installed_maps())
    a, err = maps.actor_for([[-49.2995, -25.4495], [-49.292, -25.442]])
    assert err is None
    res = a.route({"locations": [{"lon": -49.2995, "lat": -25.4495}, {"lon": -49.292, "lat": -25.442}], "costing": "auto"})
    res = res if isinstance(res, dict) else json.loads(res)
    assert res["trip"]["summary"]["length"] > 0.5
