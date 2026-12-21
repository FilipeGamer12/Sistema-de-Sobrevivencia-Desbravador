"""Comandos de instalação certos para o sistema em que o S.S.D. está rodando (Windows, macOS ou a distribuição Linux).
As telas e as mensagens de erro usam isto em vez de um comando fixo de uma distribuição só."""
import os
import shutil
import sys
from functools import lru_cache

from . import config

LLAMA_RELEASES = "https://github.com/ggml-org/llama.cpp/releases"


def _python():
    """O Python do S.S.D. (no Windows, o da pasta .venv criada pelo instalar-windows.bat)."""
    exe = sys.executable or "python"
    if config.WINDOWS:
        return f'"{exe}"' if " " in exe else exe
    return exe if sys.prefix != sys.base_prefix else "python3"


def pip(pkgs: str) -> str:
    return f"{_python()} -m pip install {pkgs}"


@lru_cache(maxsize=1)
def linux_pm():
    """Gerenciador de pacotes desta distribuição Linux (None se não reconhecer)."""
    for pm in ("pacman", "apt", "dnf", "zypper"):
        if shutil.which(pm):
            return pm
    return None


def _system(pkg_by_pm: dict, fallback: str) -> str:
    if config.WINDOWS:
        return pkg_by_pm.get("winget", fallback)
    if sys.platform == "darwin":
        return pkg_by_pm.get("brew", fallback)
    pm = linux_pm()
    return pkg_by_pm.get(pm, fallback) if pm else fallback


def llama() -> str:
    return _system({"winget": "winget install llama.cpp", "brew": "brew install llama.cpp", "pacman": "sudo pacman -S llama.cpp"},
                   f"Baixe o llama-server em {LLAMA_RELEASES} e coloque-o em {config.DIRS['bin']}")


def poppler() -> str:
    return _system({"winget": pip("pypdf"), "brew": "brew install poppler", "pacman": "sudo pacman -S poppler",
                    "apt": "sudo apt install poppler-utils", "dnf": "sudo dnf install poppler-utils", "zypper": "sudo zypper install poppler-tools"},
                   pip("pypdf"))


def gpsd() -> str:
    if config.WINDOWS or sys.platform == "darwin":
        return ""   # sem gpsd nesses sistemas: a posição vem do celular, do mapa ou de um receptor por gpsd em outra máquina
    pm = linux_pm()
    inst = {"pacman": "sudo pacman -S gpsd", "apt": "sudo apt install gpsd", "dnf": "sudo dnf install gpsd", "zypper": "sudo zypper install gpsd"}
    if shutil.which("gpsd"):
        return "sudo systemctl start gpsd"
    return inst.get(pm, "instale o gpsd") + " && sudo systemctl start gpsd"


def all_hints() -> dict:
    return {"os": "windows" if config.WINDOWS else "mac" if sys.platform == "darwin" else "linux",
            "llama": llama(), "poppler": poppler(), "gpsd": gpsd(),
            "libzim": pip("libzim"), "mesh": pip("rns lxmf"), "valhalla": pip("pyvalhalla"), "pypdf": pip("pypdf")}


if __name__ == "__main__":  # python -m ssd.hints: mostra os comandos deste computador
    for k, v in all_hints().items():
        print(f"{k:9} {v}")
    print("python   ", os.path.realpath(sys.executable))
