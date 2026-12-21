@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo == S.S.D. - Sistema de Sobrevivencia Desbravador: instalacao no Windows ==
echo.
echo Onde instalar o programa?
echo   [Enter] = aqui mesmo: %CD%
echo   ou digite outra pasta, ex.: C:\SSD   ou   D:\Programas\SSD
set "DEST="
set /p "DEST=Pasta: "
if not "%DEST%"=="" (
  if /i not "%DEST%"=="%CD%" (
    echo Copiando o programa para "%DEST%"...
    robocopy "%CD%" "%DEST%" /E /XD .venv __pycache__ *.egg-info /NFL /NDL /NJH /NJS /NP >nul
    if errorlevel 8 (echo Falha ao copiar para "%DEST%". & pause & exit /b 1)
    cd /d "%DEST%" || (echo Pasta invalida. & pause & exit /b 1)
  )
)
echo Instalando em: %CD%

set "PY=py -3"
%PY% --version >nul 2>&1 || set "PY=python"
%PY% --version >nul 2>&1 || (
  echo Python nao encontrado. Instale o Python 3.12 ou 3.13 em https://www.python.org/downloads/
  echo e marque a opcao "Add python.exe to PATH". Depois rode este arquivo de novo.
  pause & exit /b 1
)

if not exist .venv %PY% -m venv .venv || (echo Falha ao criar o ambiente. & pause & exit /b 1)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -e ".[mesh,mdns,wiki,pdf,dev]" || (echo Falha ao instalar os pacotes. & pause & exit /b 1)
.venv\Scripts\python -c "import valhalla" 2>nul || echo AVISO: o motor de rotas nao instalou (precisa de Python 3.12+). Mapas funcionam; rotas nao.

echo == Componentes do mapa (uma vez, ~15 MB) ==
.venv\Scripts\python -m ssd.vendor || echo AVISO: sem internet agora? Use depois o botao "Baixar componentes" em Mapas.

echo == Acesso pela rede (celular) ==
echo O Windows vai pedir permissao de administrador para liberar o S.S.D. no firewall.
call liberar-rede-windows.bat

where llama-server >nul 2>&1 || echo AVISO: para o Assistente (IA) instale o llama.cpp:  winget install llama.cpp
echo.
echo Pronto. Para abrir, clique duas vezes em ssd.bat na pasta %CD%
pause
