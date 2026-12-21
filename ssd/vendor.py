"""Baixa (uma vez) as bibliotecas JS do mapa e as fontes/sprites, para o mapa funcionar 100% offline."""
import io
import json
import shutil
import tarfile

from . import config, net

VENDOR = config.DATA / "vendor"
# Versões fixadas: maplibre 4.x e pmtiles 3.x têm build UMD (um <script> simples)
NPM = [
    ("maplibre-gl", "4.7.1", {"dist/maplibre-gl.js": "maplibre-gl.js", "dist/maplibre-gl.css": "maplibre-gl.css"}),
    ("pmtiles", "3.2.1", {"dist/pmtiles.js": "pmtiles.js"}),
    ("@protomaps/basemaps", "5.7.2", {"dist/basemaps.js": "basemaps.js"}),
]
ASSETS_URL = "https://codeload.github.com/protomaps/basemaps-assets/tar.gz/HEAD"
FONTS = ("Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic")
# Visualizador de PDF (páginas dos livros importados). Build "legacy" da 3.x: <script> simples, roda em celulares antigos.
PDFJS = ("pdfjs-dist", "3.11.174")


def _get(url):
    return net.get(url, timeout=120)


def installed() -> bool:
    return all((VENDOR / f).exists() for f in ("maplibre-gl.js", "pmtiles.js", "basemaps.js", "sprites/v4/light.json"))


def pdfjs_installed() -> bool:
    return all((VENDOR / "pdfjs" / f).exists() for f in ("pdf.min.js", "pdf.worker.min.js"))


def install_pdfjs():
    pkg, ver = PDFJS
    tf = tarfile.open(fileobj=io.BytesIO(_get(f"https://registry.npmjs.org/{pkg}/-/{pkg}-{ver}.tgz")), mode="r:gz")
    out = VENDOR / "pdfjs"
    (out / "standard_fonts").mkdir(parents=True, exist_ok=True)
    for m in tf.getmembers():
        if not m.isfile():
            continue
        if m.name in ("package/legacy/build/pdf.min.js", "package/legacy/build/pdf.worker.min.js"):
            (out / m.name.rsplit("/", 1)[-1]).write_bytes(tf.extractfile(m).read())
        elif m.name.startswith("package/standard_fonts/"):
            (out / "standard_fonts" / m.name.rsplit("/", 1)[-1]).write_bytes(tf.extractfile(m).read())


def install(progress=lambda *a, **k: None, parts=("maps", "pdfjs")):
    VENDOR.mkdir(parents=True, exist_ok=True)
    if "pdfjs" in parts:
        progress(msg="Baixando o visualizador de PDF…")
        install_pdfjs()
    if "maps" not in parts:
        progress(msg="Pronto")
        return
    for i, (pkg, ver, files) in enumerate(NPM):
        progress(i, len(NPM) + 1, f"Baixando {pkg}…")
        name = pkg.split("/")[-1]
        tf = tarfile.open(fileobj=io.BytesIO(_get(f"https://registry.npmjs.org/{pkg}/-/{name}-{ver}.tgz")), mode="r:gz")
        for src, dst in files.items():
            (VENDOR / dst).write_bytes(tf.extractfile(f"package/{src}").read())
    progress(len(NPM), len(NPM) + 1, "Baixando fontes e ícones do mapa…")
    tf = tarfile.open(fileobj=io.BytesIO(_get(ASSETS_URL)), mode="r:gz")
    for m in tf.getmembers():
        parts = m.name.split("/", 1)[-1]
        if m.isfile() and (parts.startswith("sprites/v4/") or any(parts.startswith(f"fonts/{f}/") for f in FONTS)):
            dest = VENDOR / parts
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(tf.extractfile(m).read())
    progress(len(NPM) + 1, len(NPM) + 1, "Pronto")


if __name__ == "__main__":  # python -m ssd.vendor
    config.ensure()
    install(lambda d=None, t=None, msg=None: print(msg or "", flush=True))
