"""Testes das telas num navegador de verdade: cada tela em celular (em pé e deitado) e em computador.
Usa o Chrome ou o Edge que já estão no computador (via Playwright); se nenhum estiver disponível, os testes são pulados.
Procura: erros de JavaScript, tela vazia, chave de texto sem tradução, conteúdo vazando para o lado no celular,
o menu ☰ e o botão SOS no celular, o menu lateral no computador e a caixa do assistente visível."""
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import tempfile
import time

import pytest

ROOT = pathlib.Path(__file__).parent.parent
sync_api = pytest.importorskip("playwright.sync_api", reason="instale o playwright (pip install playwright) para testar as telas")

ROUTES = ["", "guias", "guias/00-emergencia", "biblia", "wiki", "mda", "mapa", "ceu", "ia", "sala", "rede", "ajustes"]
SIZES = {"celular": dict(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2),
         "celular-deitado": dict(viewport={"width": 844, "height": 390}, is_mobile=True, has_touch=True, device_scale_factor=2),
         "computador": dict(viewport={"width": 1280, "height": 800})}
# chave sem texto aparece crua na tela, como "sky.modo_noturno": prefixo conhecido + ponto + nome
PREFIXES = {k.split(".")[0] for k in json.loads((ROOT / "ssd/locales/pt_BR.json").read_text(encoding="utf-8")) if "." in k}
RAW_KEY = re.compile(r"(?<![\w./])(%s)\.[a-z0-9_]+(?:\.[a-z0-9_]+)*(?![\w/])" % "|".join(sorted(PREFIXES)))
# o que é normal faltar num computador de teste sem internet nem programas extras
IGNORE = ("Failed to load resource", "net::ERR", "503", "502")


@pytest.fixture(scope="module")
def server():
    data, conf = tempfile.mkdtemp(), tempfile.mkdtemp()
    env = {**os.environ, "SSD_DATA": data, "XDG_CONFIG_HOME": conf, "PYTHONPATH": str(ROOT)}
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    p = subprocess.Popen([sys.executable, "-c", "import uvicorn; from ssd.app import create_app; "
                          f"uvicorn.run(create_app(), host='127.0.0.1', port={port}, log_level='warning')"], env=env, cwd=ROOT)
    for _ in range(150):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError:
            time.sleep(0.1)
    yield f"http://127.0.0.1:{port}"
    p.terminate(); p.wait(10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as pw:
        b = None
        for opts in ({"channel": "chrome"}, {"channel": "msedge"}, {}):
            try:
                b = pw.chromium.launch(**opts); break
            except Exception:  # noqa — esse navegador não está instalado
                continue
        if b is None:
            pytest.skip("Nenhum navegador encontrado (instale o Chrome ou o Edge, ou rode: playwright install chromium)")
        yield b
        b.close()


def open_page(browser, size):
    ctx = browser.new_context(**SIZES[size])
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and not any(i in m.text for i in IGNORE) and page.errors.append(m.text))
    return ctx, page


def go(page, server, route):
    page.goto("about:blank")
    page.goto(f"{server}/#/{route}")
    page.wait_for_function("document.querySelector('#view')?.children.length > 0", timeout=10000)
    page.wait_for_timeout(400)


@pytest.mark.parametrize("size", SIZES)
def test_todas_as_telas(server, browser, size):
    ctx, page = open_page(browser, size)
    problems = []
    for r in ROUTES:
        go(page, server, r)
        text = page.inner_text("body")
        raw = sorted({m.group(0) for m in RAW_KEY.finditer(text) if not re.search(r"\.(br|com|org|net|local)$", m.group(0))})  # endereços
        if raw:
            problems.append(f"#/{r}: texto sem tradução {raw}")
        if size != "computador":
            over = page.evaluate("""() => { const w = innerWidth + 1, bad = [];
                if (document.documentElement.scrollWidth > w) bad.push('página ' + document.documentElement.scrollWidth);
                for (const el of document.querySelectorAll('#view *')) { const r = el.getBoundingClientRect();
                  if (r.width && r.right > w + 2 && getComputedStyle(el).position !== 'fixed' && !el.closest('.sugs, .mres, pre, table, .chat, .scroll-x'))
                    bad.push((el.id ? '#' + el.id : el.tagName.toLowerCase() + '.' + [...el.classList].join('.')) + ' ' + Math.round(r.right)); }
                return bad.slice(0, 5); }""")
            if over:
                problems.append(f"#/{r}: passa da largura da tela: {over}")
    problems += [f"erro de JavaScript: {e}" for e in page.errors]
    ctx.close()
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("size", ["celular", "celular-deitado"])
def test_menu_e_sos_no_celular(server, browser, size):
    ctx, page = open_page(browser, size)
    go(page, server, "")
    assert page.is_visible("#menubtn") and page.is_visible("#sosbtn")
    assert not page.locator("#rail").is_visible()                          # menu fechado
    page.click("#menubtn")
    page.wait_for_timeout(350)
    assert page.locator("#rail").is_visible()
    page.click("#rail a[href='#/guias']")
    page.wait_for_timeout(350)
    assert page.url.endswith("#/guias") and not page.locator("#rail").is_visible()
    assert page.inner_text("#tbtitle") == "Guias"
    page.click("#sosbtn")
    assert page.locator("#sos a[href='tel:192']").is_visible()
    page.keyboard.press("Escape")
    assert not page.locator("#sos").is_visible()
    ctx.close()


def test_menu_lateral_no_computador(server, browser):
    ctx, page = open_page(browser, "computador")
    go(page, server, "")
    assert page.locator("#rail").is_visible() and not page.is_visible("#topbar")
    assert page.locator("#rail a").count() >= 10
    ctx.close()


@pytest.mark.parametrize("size", ["celular", "celular-deitado"])
def test_assistente_cabe_na_tela(server, browser, size):
    ctx, page = open_page(browser, size)
    go(page, server, "ia")
    box = page.locator(".chatbox textarea").bounding_box()
    h = SIZES[size]["viewport"]["height"]
    assert box and box["y"] > 0 and box["y"] + box["height"] <= h, f"caixa de pergunta fora da tela: {box}"
    log = page.locator(".chatbox .chat").bounding_box()
    assert log["height"] > h * (0.25 if size == "celular-deitado" else 0.4), "a conversa ficou pequena demais"
    ctx.close()
