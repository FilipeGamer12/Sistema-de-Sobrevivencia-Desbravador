"""Pasta de dados e de configuração temporárias, iguais para todos os testes (definidas antes de importar o ssd)."""
import os
import pathlib
import sys
import tempfile

os.environ.setdefault("SSD_DATA", tempfile.mkdtemp())
os.environ.setdefault("XDG_CONFIG_HOME", tempfile.mkdtemp())
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

# o anúncio ssd.local (mDNS) não serve para os testes e deixa avisos do zeroconf ao fechar cada servidor
from ssd import config  # noqa: E402
config.update({"mdns": False})
