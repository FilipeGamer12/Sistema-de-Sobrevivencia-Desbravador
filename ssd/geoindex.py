"""Busca de lugares sem internet: lê os nomes (cidades, bairros, ruas, pontos de interesse) que já vêm dentro
do mapa offline (.pmtiles, blocos vetoriais no padrão Mapbox Vector Tile) e monta um índice SQLite FTS5.
Tudo em Python puro: leitura do PMTiles v3, protobuf mínimo e decodificação das geometrias."""
import gzip
import math
import sqlite3
import struct
import time
import unicodedata
import zlib
from pathlib import Path

# ---------------- PMTiles v3 ----------------


def _varint(buf, pos):
    r = s = 0
    while True:
        b = buf[pos]; pos += 1
        r |= (b & 0x7F) << s
        if b < 0x80:
            return r, pos
        s += 7


def _decompress(data, kind):
    if kind in (0, 1):
        return data
    if kind == 2:
        return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else zlib.decompress(data)
    raise ValueError(f"compressão {kind} não suportada")


def _rotate(n, x, y, rx, ry):
    if ry == 0:
        if rx == 1:
            x, y = n - 1 - x, n - 1 - y
        x, y = y, x
    return x, y


def tileid_to_zxy(tid):
    acc = 0
    for z in range(32):
        num = 1 << (2 * z)
        if acc + num > tid:
            t, n, s, x, y = tid - acc, 1 << z, 1, 0, 0
            while s < n:
                rx = 1 & (t // 2)
                ry = 1 & (t ^ rx)
                x, y = _rotate(s, x, y, rx, ry)
                x += s * rx; y += s * ry
                t //= 4; s *= 2
            return z, x, y
        acc += num
    raise ValueError(tid)


def zoom_range(z):
    """Intervalo de tile_id de um nível de zoom: [início, fim)."""
    start = sum(1 << (2 * i) for i in range(z))
    return start, start + (1 << (2 * z))


class PMTiles:
    def __init__(self, path):
        self.f = open(path, "rb")
        h = self.f.read(127)
        if h[:7] != b"PMTiles" or h[7] != 3:
            raise ValueError("não é um PMTiles v3")
        (self.root_off, self.root_len, _mo, _ml, self.leaf_off, _ll, self.data_off, _dl,
         _a, _e, _c) = struct.unpack_from("<11Q", h, 8)
        self.internal_comp, self.tile_comp, self.tile_type, self.minzoom, self.maxzoom = h[97], h[98], h[99], h[100], h[101]

    def close(self):
        self.f.close()

    def _read(self, off, n):
        self.f.seek(off)
        return self.f.read(n)

    def _dir(self, off, n):
        b = _decompress(self._read(off, n), self.internal_comp)
        cnt, p = _varint(b, 0)
        ids, runs, lens, offs = [], [], [], []
        last = 0
        for _ in range(cnt):
            v, p = _varint(b, p); last += v; ids.append(last)
        for _ in range(cnt):
            v, p = _varint(b, p); runs.append(v)
        for _ in range(cnt):
            v, p = _varint(b, p); lens.append(v)
        for i in range(cnt):
            v, p = _varint(b, p)
            offs.append(offs[i - 1] + lens[i - 1] if v == 0 and i > 0 else v - 1)
        return list(zip(ids, runs, lens, offs))

    def entries(self, z):
        """Blocos (tile_id, run_length, offset, length) de um nível de zoom, em ordem."""
        lo, hi = zoom_range(z)

        def walk(entries):
            for i, (tid, run, ln, off) in enumerate(entries):
                if run == 0:  # diretório-folha: só desce se puder conter blocos deste zoom
                    nxt = entries[i + 1][0] if i + 1 < len(entries) else 1 << 62
                    if nxt > lo and tid < hi:
                        yield from walk(self._dir(self.leaf_off + off, ln))
                elif tid + run > lo and tid < hi:
                    yield tid, run, self.data_off + off, ln
        yield from walk(self._dir(self.root_off, self.root_len))

    def tile(self, off, ln):
        return _decompress(self._read(off, ln), self.tile_comp)


# ---------------- Mapbox Vector Tile (só o necessário) ----------------


def _fields(buf, start=0, end=None):
    end = len(buf) if end is None else end
    p = start
    while p < end:
        key, p = _varint(buf, p)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, p = _varint(buf, p); yield f, 0, v
        elif wt == 2:
            n, p = _varint(buf, p); yield f, 2, (p, p + n); p += n
        elif wt == 1:
            yield f, 1, buf[p:p + 8]; p += 8
        elif wt == 5:
            yield f, 5, buf[p:p + 4]; p += 4
        else:
            raise ValueError("protobuf inválido")


def _packed(buf, rng):
    p, end = rng
    out = []
    while p < end:
        v, p = _varint(buf, p); out.append(v)
    return out


def _value(buf, rng):
    for f, wt, v in _fields(buf, *rng):
        if f == 1: return bytes(buf[v[0]:v[1]]).decode("utf-8", "replace")
        if f == 2: return struct.unpack("<f", v)[0]
        if f == 3: return struct.unpack("<d", v)[0]
        if f in (4, 5): return v
        if f == 6: return (v >> 1) ^ -(v & 1)
        if f == 7: return bool(v)
    return None


def _anchor(geom, gtype):
    """Um ponto representativo da geometria (coordenadas do bloco)."""
    x = y = 0
    pts = []
    i = 0
    while i < len(geom):
        cmd, cnt = geom[i] & 7, geom[i] >> 3; i += 1
        if cmd in (1, 2):
            for _ in range(cnt):
                dx, dy = geom[i], geom[i + 1]; i += 2
                x += (dx >> 1) ^ -(dx & 1); y += (dy >> 1) ^ -(dy & 1)
                pts.append((x, y))
                if gtype == 1:
                    return pts[0]
        if len(pts) > 400:
            break
    if not pts:
        return None
    if gtype == 3:  # polígono: média dos vértices do primeiro anel
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    return pts[len(pts) // 2]  # linha: um vértice do meio


def features(data, layers, keys=("name", "kind", "kind_detail", "population")):
    """Gera (camada, propriedades, (px, py, extensão)) dos elementos com nome."""
    buf = memoryview(data)
    for f, wt, rng in _fields(buf):
        if f != 3 or wt != 2:
            continue
        name, feats, ks, vs, extent = None, [], [], [], 4096
        for lf, lwt, lv in _fields(buf, *rng):
            if lf == 1: name = bytes(buf[lv[0]:lv[1]]).decode()
            elif lf == 2: feats.append(lv)
            elif lf == 3: ks.append(bytes(buf[lv[0]:lv[1]]).decode())
            elif lf == 4: vs.append(lv)
            elif lf == 5: extent = lv
        if name not in layers:
            continue
        want = {i for i, k in enumerate(ks) if k in keys}
        if not want:
            continue
        cache = {}
        for fr in feats:
            tags = geom = None; gtype = 0
            for ff, fwt, fv in _fields(buf, *fr):
                if ff == 2: tags = _packed(buf, fv)
                elif ff == 3: gtype = fv
                elif ff == 4: geom = fv
            if not tags:
                continue
            props = {}
            for j in range(0, len(tags) - 1, 2):
                if tags[j] in want:
                    vi = tags[j + 1]
                    if vi not in cache:
                        cache[vi] = _value(buf, vs[vi])
                    props[ks[tags[j]]] = cache[vi]
            if not props.get("name") or geom is None:
                continue
            a = _anchor(_packed(buf, geom), gtype)
            if a:
                yield name, props, (a[0], a[1], extent)


def to_lonlat(z, x, y, px, py, extent):
    n = 1 << z
    fx, fy = (x + px / extent) / n, (y + py / extent) / n
    return fx * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * fy))))


# ---------------- índice ----------------

LAYERS = ("places", "pois", "roads", "water")
# quanto mais importante, mais cedo aparece nos resultados
IMPORTANCE = {"country": 8, "region": 7, "locality": 5, "macrohood": 4.5, "neighbourhood": 4,
              "aerodrome": 5, "hospital": 5, "highway": 3, "major_road": 3, "river": 2, "lake": 2}
# categoria em português: entra na busca ("farmácia", "posto", "mercado") e aparece no resultado
KIND_PT = {
    "country": "país", "region": "estado", "locality": "cidade", "macrohood": "região", "neighbourhood": "bairro",
    "highway": "rodovia", "major_road": "avenida rua", "medium_road": "rua", "minor_road": "rua", "path": "trilha caminho",
    "pedestrian": "calçadão", "track": "estrada de terra", "rail": "ferrovia", "ferry": "balsa",
    "river": "rio", "stream": "córrego riacho arroio", "canal": "canal", "lake": "lago lagoa", "water": "água lago",
    "bay": "baía", "reef": "recife", "dock": "doca",
    "supermarket": "supermercado mercado", "convenience": "mercadinho conveniência", "marketplace": "feira mercado",
    "general": "armazém", "bakery": "padaria", "pharmacy": "farmácia drogaria", "hospital": "hospital",
    "clinic": "clínica posto de saúde", "doctors": "consultório médico", "fuel": "posto de combustível gasolina",
    "school": "escola", "kindergarten": "creche escola infantil", "childcare": "creche", "university": "universidade",
    "college": "faculdade", "library": "biblioteca", "place_of_worship": "igreja templo", "religious": "igreja",
    "park": "parque praça", "pitch": "campo quadra", "sports_centre": "centro esportivo ginásio", "stadium": "estádio",
    "sports_hall": "ginásio", "fitness_centre": "academia", "swimming_pool": "piscina", "restaurant": "restaurante",
    "fast_food": "lanchonete", "cafe": "café", "bar": "bar", "pub": "bar", "hotel": "hotel", "motel": "motel",
    "love_hotel": "motel", "guest_house": "pousada", "camp_site": "camping", "bank": "banco", "atm": "caixa eletrônico",
    "post_office": "correios", "police": "polícia delegacia", "fire_station": "bombeiros", "townhall": "prefeitura",
    "courthouse": "fórum", "prison": "presídio", "military": "quartel militar", "community_centre": "centro comunitário",
    "social_facility": "assistência social", "cemetery": "cemitério", "grave_yard": "cemitério",
    "bus_station": "rodoviária terminal de ônibus", "aerodrome": "aeroporto", "helipad": "heliporto",
    "parking": "estacionamento", "car": "concessionária", "car_repair": "oficina mecânica", "car_parts": "autopeças",
    "tyres": "borracharia pneus", "motorcycle": "motos", "hardware": "ferragens material de construção",
    "doityourself": "material de construção", "mall": "shopping", "department_store": "loja de departamentos",
    "clothes": "roupas", "furniture": "móveis", "electronics": "eletrônicos", "pet": "pet shop", "variety_store": "variedades",
    "museum": "museu", "theatre": "teatro", "arts_centre": "centro cultural", "attraction": "atração turística",
    "beach": "praia", "peak": "pico morro", "cape": "cabo ponta", "wood": "mata", "forest": "floresta",
    "nature_reserve": "reserva", "protected_area": "área protegida", "garden": "jardim", "marina": "marina",
    "recycling": "reciclagem", "landfill": "aterro", "industrial": "área industrial", "commercial": "área comercial",
    "residential": "área residencial", "farmyard": "fazenda sítio", "farmland": "lavoura", "winery": "vinícola",
    "water_park": "parque aquático", "nightclub": "boate", "studio": "estúdio", "events_venue": "espaço de eventos",
}
SKIP_KINDS = {"administrative", "statistical", "cadastral", "yes", "other", "building", "construction", "grass",
              "coastline", "aboriginal_lands", "agrarian", "quarry", "meadow", "garages", "earth"}


def fold(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def open_db(path):
    con = sqlite3.connect(path, check_same_thread=False)
    con.executescript("""
      PRAGMA journal_mode=WAL;
      CREATE TABLE IF NOT EXISTS place(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, layer TEXT, lon REAL, lat REAL,
                                       imp REAL, map TEXT, tipo TEXT);
      CREATE INDEX IF NOT EXISTS place_area ON place(layer, lat);
      CREATE INDEX IF NOT EXISTS place_map ON place(map);
      CREATE VIRTUAL TABLE IF NOT EXISTS place_fts USING fts5(name, tipo, content='place', content_rowid='id',
                                       tokenize='unicode61 remove_diacritics 2');
      CREATE TABLE IF NOT EXISTS indexed(map TEXT PRIMARY KEY, mtime INTEGER, zoom INTEGER, count INTEGER, at REAL);
    """)
    return con


def remove(db_path, map_id):
    con = open_db(db_path)
    with con:
        con.execute("DELETE FROM place WHERE map=?", (map_id,))
        con.execute("DELETE FROM indexed WHERE map=?", (map_id,))
        con.execute("INSERT INTO place_fts(place_fts) VALUES('rebuild')")
    con.execute("VACUUM")
    con.close()


def build(pm_path, db_path, map_id, progress=lambda **k: None, max_zoom=14):
    """Percorre o mapa e guarda os nomes. Lugares (cidades, bairros) nos zooms até 11; ruas, rios e
    pontos de interesse no zoom mais detalhado disponível (até 14). ~1 min para uma região grande."""
    pm = PMTiles(pm_path)
    con = open_db(db_path)
    try:
        con.execute("DELETE FROM place WHERE map=?", (map_id,))
        seen, rows, total = set(), [], 0
        detail = min(pm.maxzoom, max_zoom)
        plan = [(z, ("places",)) for z in range(pm.minzoom, min(detail, 12))] + [(detail, LAYERS)]
        t0 = time.time()
        sql = "INSERT INTO place(name,kind,layer,lon,lat,imp,map,tipo) VALUES(?,?,?,?,?,?,?,?)"
        for z, layers in plan:
            ents = list(pm.entries(z))
            for k, (tid, run, off, ln) in enumerate(ents):
                if k % 500 == 0:
                    progress(done=k, total=len(ents), msg=f"Preparando a busca: {total} nomes")
                try:
                    data = pm.tile(off, ln)
                except Exception:
                    continue
                _, x, y = tileid_to_zxy(tid)  # blocos repetidos (mar aberto) não têm nomes novos
                for layer, p, (px, py, ext) in features(data, layers):
                    kind = str(p.get("kind") or layer)
                    if kind in SKIP_KINDS:
                        continue
                    lon, lat = to_lonlat(z, x, y, px, py, ext)
                    # a mesma rua aparece em vários blocos: um registro por nome a cada ~1 km
                    key = (p["name"], kind, round(lon, 2), round(lat, 2))
                    if key in seen:
                        continue
                    seen.add(key)
                    imp = IMPORTANCE.get(kind, 2 if layer == "pois" else 1)
                    pop = p.get("population")
                    if isinstance(pop, (int, float)) and pop > 0:
                        imp += math.log10(pop) / 2  # cidade grande pesa mais que vilarejo
                    rows.append((p["name"], kind, layer, round(lon, 5), round(lat, 5), round(imp, 2), map_id, KIND_PT.get(kind, "")))
                    total += 1
                if len(rows) > 5000:
                    con.executemany(sql, rows); rows.clear()
        con.executemany(sql, rows)
        progress(msg="Organizando o índice…")
        con.execute("INSERT INTO place_fts(place_fts) VALUES('rebuild')")
        con.execute("INSERT OR REPLACE INTO indexed VALUES(?,?,?,?,?)",
                    (map_id, int(Path(pm_path).stat().st_mtime), detail, total, time.time()))
        con.commit()
        progress(msg=f"Busca pronta: {total} nomes ({time.time() - t0:.0f} s)")
        return total
    finally:
        pm.close()
        con.close()


# ---------------- busca ----------------
_COORD = __import__("re").compile(r"^\s*(-?\d{1,2}(?:[.,]\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:[.,]\d+)?)\s*$")


def parse_coords(q):
    m = _COORD.match(q)
    if not m:
        return None
    lat, lon = (float(v.replace(",", ".")) for v in m.groups())
    return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def km(lat1, lon1, lat2, lon2):
    r = math.pi / 180
    a = math.sin((lat2 - lat1) * r / 2) ** 2 + math.cos(lat1 * r) * math.cos(lat2 * r) * math.sin((lon2 - lon1) * r / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1, a)))


def search(con, q, lat=None, lon=None, limit=12):
    words = [w for w in __import__("re").findall(r"\w+", fold(q)) if not w.isdigit()]  # número da casa não está no mapa
    if not words:
        return []
    match = " ".join(f'"{w}"*' for w in words)
    rows = con.execute(
        "SELECT p.name, p.kind, p.layer, p.lon, p.lat, p.imp, bm25(place_fts, 10.0, 2.0) FROM place_fts "
        "JOIN place p ON p.id = place_fts.rowid WHERE place_fts MATCH ? ORDER BY bm25(place_fts, 10.0, 2.0) LIMIT 600",
        (match,)).fetchall()
    # busca por categoria ("farmácia", "posto", "mercado"): o que interessa é o que está perto
    near_rows = []
    if lat is not None:
        near_rows = con.execute(
            "SELECT name, kind, layer, lon, lat, imp, 0 FROM place WHERE id IN "
            "(SELECT rowid FROM place_fts WHERE place_fts MATCH ?) AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? LIMIT 400",
            ("tipo : (" + match + ")", lat - .4, lat + .4, lon - .4, lon + .4)).fetchall()
    fq = " ".join(words)
    scored, done = [], set()
    for name, kind, layer, plon, plat, imp, _bm in near_rows + rows:
        if (name, kind, plon, plat) in done:
            continue
        done.add((name, kind, plon, plat))
        fn, ft = fold(name), fold(KIND_PT.get(kind, ""))
        d = km(lat, lon, plat, plon) if lat is not None else None
        far = 0 if d is None else math.log10(1 + d)
        tt = ft.split()
        if any(any(t.startswith(w) for t in tt) for w in words) and \
                all(any(t.startswith(w) for t in tt + fn.split()) for w in words):
            s = 10 - 3 * far if d is not None else 3  # é da categoria pedida (ex.: "farmácia nissei"): vale o mais perto
        else:
            s = imp + (6 if fn == fq else 3 if fn.startswith(fq) else 1.5 if all(w in fn for w in words) else 0) - 1.6 * far
        scored.append((s, d, name, kind, layer, plon, plat))
    scored.sort(key=lambda r: -r[0])
    out = []
    for s, d, name, kind, layer, plon, plat in scored:
        # trechos da mesma rua/rio: mostra um só (o mais bem colocado)
        if any(o["name"] == name and o["kind"] == kind and km(o["lat"], o["lon"], plat, plon) < 8 for o in out):
            continue
        out.append({"name": name, "kind": kind, "layer": layer, "lon": plon, "lat": plat,
                    "tipo": KIND_PT.get(kind, "").split(" ")[0] if KIND_PT.get(kind) else kind.replace("_", " "),
                    "km": round(d, 1) if d is not None else None})
        if len(out) >= limit:
            break
    for o in out:
        if o["layer"] != "places" or o["kind"] == "neighbourhood":
            o["near"] = near_place(con, o["lat"], o["lon"], exclude=o["name"])
    return out


def near_place(con, lat, lon, exclude=None):
    """Cidade (ou bairro) mais próxima, para dar contexto: "Rua XV de Novembro — Curitiba"."""
    best = None
    for name, kind, plat, plon in con.execute(
            "SELECT name, kind, lat, lon FROM place WHERE layer='places' AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? "
            "AND kind IN ('locality','neighbourhood')", (lat - .15, lat + .15, lon - .15, lon + .15)):
        if name == exclude:
            continue
        d = km(lat, lon, plat, plon) * (1 if kind == "locality" else 2.5)  # prefere a cidade ao bairro
        if best is None or d < best[0]:
            best = (d, name)
    return best[1] if best else None
