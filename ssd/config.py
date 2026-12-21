"""Caminhos e configurações. Tudo mora em ~/.local/share/ssd (dados) e ~/.config/ssd (config)."""
import json
import sys
import os
from pathlib import Path

PKG = Path(__file__).parent
WINDOWS = sys.platform == "win32"
EXE = ".exe" if WINDOWS else ""
DATA = Path(os.environ.get("SSD_DATA", Path.home() / ".local/share/ssd"))
CONF_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "ssd"
CONF_FILE = CONF_DIR / "config.json"

# Nome anterior do projeto: na primeira vez, move os dados já baixados (mapas, Wikipédia, modelos…) para as pastas novas.
_OLD = "nomad"  # único lugar que ainda cita o nome antigo: só para achar os dados de antes


def _migrate_legacy():
    for new, old in ((DATA, Path.home() / ".local/share" / _OLD), (CONF_DIR, CONF_DIR.parent / _OLD)):
        if "SSD_DATA" not in os.environ and old.is_dir() and not new.exists():
            try:
                new.parent.mkdir(parents=True, exist_ok=True)
                old.rename(new)
            except OSError:
                pass


_migrate_legacy()

DIRS = {n: DATA / n for n in ("maps", "bible", "guides", "models", "bin", "mesh", "routing")}

DEFAULTS = {
    "host": "0.0.0.0",          # 0.0.0.0 = acessível pela rede local/mesh; 127.0.0.1 = só este PC
    "port": 8765,
    "https_port": 8443,         # HTTPS para celulares (o navegador só libera o GPS em https); 0 = desliga
    "lang": "pt_BR",
    "mdns": True,               # anuncia http://ssd.local
    "ai_enabled": True,
    "ai_idle_minutes": 5,       # descarrega o modelo da RAM após esse tempo parado
    "ai_model": "small",
    "ai_threads": 0,            # 0 = automático
    "allow_ip_geolocation": False,
    "online_search": True,
    "log_interval_min": 5,      # resumo do estado no console a cada N minutos (0 = desliga)
    # telas que os outros aparelhos da rede podem abrir (o computador do S.S.D. sempre vê todas)
    "client_menus": ["guias", "biblia", "wiki", "mda", "mapa", "ceu", "ia", "sala", "rede"],
    "mesh_enabled": False,
    "mesh_name": "S.S.D.",
    # internet compartilhada por Wi-Fi (vazio = automático: SSD-<nome da estação> e uma senha sorteada)
    "hotspot_ssid": "",
    "hotspot_pass": "",
    # outras estações S.S.D. podem copiar mapas, Wikipédia, páginas do MDA e guias daqui
    "sync_share": False,
}
# Chaves que a interface pode alterar
EDITABLE = set(DEFAULTS) - {"port", "https_port"}


_which = {}


def which(name):
    """shutil.which com cache de 60 s: percorrer um PATH longo a cada consulta das telas custa dezenas de ms."""
    import shutil
    import time
    hit = _which.get(name)
    if hit and time.time() - hit[1] < 60:
        return hit[0]
    r = shutil.which(name)
    _which[name] = (r, time.time())
    return r


def ensure():
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    for d in DIRS.values():
        d.mkdir(parents=True, exist_ok=True)


def load() -> dict:
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(CONF_FILE.read_text(encoding="utf-8")))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    if os.environ.get("SSD_PORT"):  # porta passada por "ssd serve --port"
        cfg["port"] = int(os.environ["SSD_PORT"])
    return cfg


def save(cfg: dict):
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    CONF_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def update(changes: dict) -> dict:
    cfg = load()
    for k, v in changes.items():
        if k in EDITABLE and type(v) is type(DEFAULTS[k]):
            cfg[k] = v
    save(cfg)
    return cfg
