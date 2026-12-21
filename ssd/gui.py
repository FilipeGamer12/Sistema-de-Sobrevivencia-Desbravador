"""Janela própria (pywebview + WebKitGTK). O servidor roda numa thread; a janela só aponta para ele."""
import threading
import time
import urllib.request

import uvicorn

from . import config
from .app import create_app


def start_server(host, port, https_port=0):
    app = create_app()
    cfg = uvicorn.Config(app, host=host, port=port, log_level="warning",
                         workers=1, access_log=False, timeout_keep_alive=5)
    server = uvicorn.Server(cfg)
    threading.Thread(target=server.run, daemon=True).start()
    if https_port and host != "127.0.0.1":  # GPS do celular exige https
        from .tls import start_https
        start_https(app, host, https_port)
    for _ in range(100):  # espera subir
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/modules", timeout=0.5)
            return server
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("Servidor não iniciou")


def run_gui():
    cfg = config.load()
    server = start_server(cfg["host"], cfg["port"], cfg["https_port"])
    url = f"http://127.0.0.1:{cfg['port']}"
    try:
        import webview
        webview.create_window("S.S.D. — Sistema de Sobrevivência Desbravador", url, width=1180, height=760, min_size=(380, 520),
                              text_select=True)  # sem isso a janela não deixa selecionar texto
        try:  # guarda o armazenamento da página entre reinícios (por padrão a janela usa modo privado)
            webview.start(private_mode=False, storage_path=str(config.DATA / "janela"))
        except TypeError:  # pywebview antigo
            webview.start()
        server.should_exit = True
    except Exception as e:  # sem pywebview ou sem motor de janela: usa o navegador
        import webbrowser
        __import__("logging").getLogger("ssd").warning("Janela própria indisponível (%s). Abrindo no navegador: %s  (Ctrl+C para sair)", e, url)
        webbrowser.open(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
