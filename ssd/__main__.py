import argparse
import os
import threading
import webbrowser

import uvicorn

from . import config, log


def main():
    p = argparse.ArgumentParser(prog="ssd", description="S.S.D.")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("gui", help="abre a janela própria (padrão)")
    s = sub.add_parser("serve", help="só o servidor (abra no navegador)")
    s.add_argument("--host"); s.add_argument("--port", type=int)
    s.add_argument("--open", action="store_true", help="abre o navegador")
    i = sub.add_parser("import-pdf", help="importa um PDF (ex.: The Book) como guia pesquisável")
    i.add_argument("pdf"); i.add_argument("--name", default="the-book")
    i.add_argument("--title", default="The Book")
    a = p.parse_args()
    if a.cmd != "import-pdf":
        log.setup()

    if a.cmd == "serve":
        cfg = config.load()
        host, port = a.host or cfg["host"], a.port or cfg["port"]
        os.environ["SSD_PORT"] = str(port)
        if a.open:
            threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
        from .app import create_app
        app = create_app()
        if cfg["https_port"] and host != "127.0.0.1":  # GPS do celular exige https
            from .tls import start_https
            start_https(app, host, cfg["https_port"])
        uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)
    elif a.cmd == "import-pdf":
        config.ensure()
        from .modules import guides
        n = guides.import_pdf(a.pdf, a.name, a.title)
        print(f"{n} páginas importadas em {config.DIRS['guides']}")
    else:
        from .gui import run_gui
        run_gui()


if __name__ == "__main__":
    main()
