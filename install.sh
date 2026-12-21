#!/usr/bin/env bash
# Instalação no Linux: Arch/CachyOS/Manjaro (pacman), Debian/Ubuntu/Mint (apt), Fedora (dnf) e openSUSE (zypper).
# Uso: ./install.sh   (inclui o motor de rotas Valhalla, ~60 MB)
set -euo pipefail
cd "$(dirname "$0")"

echo "== S.S.D. - Sistema de Sobrevivência Desbravador =="
read -r -p "Pasta de instalação [Enter = $PWD]: " DEST || true
DEST="${DEST/#\~/$HOME}"
if [ -n "${DEST:-}" ] && [ "$(realpath -m "$DEST")" != "$PWD" ]; then
  mkdir -p "$DEST"
  echo "==> Copiando o programa para $DEST"
  tar --exclude=.venv --exclude=__pycache__ --exclude='*.egg-info' -cf - . | tar -xf - -C "$DEST"
  cd "$DEST"
fi
echo "==> Instalando em: $PWD"

echo "==> Pacotes do sistema"
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"
opt() { "$@" >/dev/null 2>&1; }   # opcionais: não interrompem a instalação se não existirem nos repositórios
if command -v pacman >/dev/null; then
  $SUDO pacman -S --needed --noconfirm python python-gobject webkit2gtk-4.1 gtk3 poppler
  opt $SUDO pacman -S --needed --noconfirm llama.cpp || echo "AVISO: 'llama.cpp' não está nos repositórios. Para usar a IA instale-o (AUR: llama.cpp ou llama.cpp-vulkan)."
  opt $SUDO pacman -S --needed --noconfirm gpsd || echo "AVISO: gpsd não instalado (só é preciso para receptor GPS USB/serial)."
elif command -v apt-get >/dev/null; then
  $SUDO apt-get update -qq
  $SUDO apt-get install -y -qq python3 python3-venv python3-pip python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1 poppler-utils
  opt $SUDO apt-get install -y -qq llama.cpp || echo "AVISO: 'llama.cpp' não está nos repositórios. Para usar a IA, baixe o llama-server em https://github.com/ggml-org/llama.cpp/releases"
  opt $SUDO apt-get install -y -qq gpsd || echo "AVISO: gpsd não instalado (só é preciso para receptor GPS USB/serial)."
elif command -v dnf >/dev/null; then
  $SUDO dnf install -y python3 python3-gobject gtk3 webkit2gtk4.1 poppler-utils
  opt $SUDO dnf install -y llama-cpp || echo "AVISO: 'llama.cpp' não está nos repositórios. Para usar a IA, baixe o llama-server em https://github.com/ggml-org/llama.cpp/releases"
  opt $SUDO dnf install -y gpsd || echo "AVISO: gpsd não instalado (só é preciso para receptor GPS USB/serial)."
elif command -v zypper >/dev/null; then
  $SUDO zypper --non-interactive install python3 python3-gobject python3-gobject-Gdk typelib-1_0-WebKit2-4_1 poppler-tools
  opt $SUDO zypper --non-interactive install gpsd || echo "AVISO: gpsd não instalado (só é preciso para receptor GPS USB/serial)."
else
  echo "AVISO: não reconheci o gerenciador de pacotes. Instale à mão: Python 3.12+, PyGObject, GTK 3, WebKit2GTK 4.1 e poppler."
fi
# o Python que enxerga o PyGObject do sistema (a janela própria precisa dele)
PY=""
for c in /usr/bin/python3 /usr/bin/python3.1[0-9] python3 python; do
  if command -v "$c" >/dev/null && "$c" -c "import gi" 2>/dev/null; then PY="$c"; break; fi
done
[ -z "$PY" ] && { PY=python3; command -v python3 >/dev/null || PY=python; echo "AVISO: o PyGObject não foi encontrado; a janela própria pode não abrir (use: ssd serve --open)."; }
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))' || { echo "Precisa do Python 3.10 ou mais novo (3.12+ para as rotas)."; exit 1; }

echo "==> Ambiente Python"
"$PY" -m venv --system-site-packages .venv
. .venv/bin/activate
pip install -q --upgrade pip
pip install -q -e ".[mesh,mdns,wiki,pdf,dev]"   # inclui o motor de rotas (pyvalhalla) por padrão
python -c "import valhalla" 2>/dev/null || echo "AVISO: o motor de rotas não instalou (precisa de Python 3.12+). Mapas funcionam; rotas não."

echo "==> Componentes do mapa (uma vez, ~15 MB)"
python -m ssd.vendor || echo "AVISO: sem internet agora? Rode depois o botão 'Baixar componentes' em Mapas."

echo "==> Acesso pela rede (celular)"
# portas: 8765 página, 8443 página segura (GPS do celular), 5353/udp ssd.local, 29716 e 42671/udp malha Reticulum
if command -v ufw >/dev/null && $SUDO ufw status 2>/dev/null | grep -qi "status: active"; then
  for p in 8765/tcp 8443/tcp 5353/udp 29716/udp 42671/udp; do $SUDO ufw allow "$p" comment "S.S.D." >/dev/null; done
  echo "Firewall (ufw): portas do S.S.D. liberadas."
elif command -v firewall-cmd >/dev/null && $SUDO firewall-cmd --state 2>/dev/null | grep -q running; then
  for p in 8765/tcp 8443/tcp 5353/udp 29716/udp 42671/udp; do $SUDO firewall-cmd --permanent --add-port="$p" >/dev/null; done
  $SUDO firewall-cmd --reload >/dev/null
  echo "Firewall (firewalld): portas do S.S.D. liberadas."
else
  echo "Nenhum firewall ativo (ufw/firewalld): nada a liberar."
fi

echo "==> Atalhos"
mkdir -p ~/.local/bin ~/.local/share/applications
cat > ~/.local/bin/ssd <<LAUNCH
#!/usr/bin/env bash
exec "$PWD/.venv/bin/python" -m ssd "\$@"
LAUNCH
chmod +x ~/.local/bin/ssd
cat > ~/.local/share/applications/ssd.desktop <<DESK
[Desktop Entry]
Type=Application
Name=S.S.D.
Comment=Mapas, guias, Bíblia, assistente e rede offline
Exec=$HOME/.local/bin/ssd gui
Terminal=false
Categories=Utility;
DESK
echo "Pronto. Abra 'S.S.D.' no menu, ou rode: ssd   (navegador: ssd serve --open)"
