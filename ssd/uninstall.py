"""Desinstalação pelo botão em Ajustes.

O S.S.D. não consegue apagar a si mesmo enquanto roda (o Windows trava arquivos em uso). Então ele escreve um
pequeno script na pasta temporária, abre esse script numa janela própria e se encerra; o script espera o
S.S.D. fechar e apaga o que foi escolhido. A pasta do projeto (código e instaladores) NÃO é apagada: pode ter
trabalho seu ali; o script diz onde ela está para você apagar se quiser."""
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import config

log = logging.getLogger("ssd")
ROOT = Path(__file__).resolve().parents[1]          # pasta do projeto (onde estão instalar-windows.bat, ssd.bat…)
VENV = ROOT / ".venv"
WIN = sys.platform == "win32"
FW_RULES = ["SSD (web)", "SSD (https)", "SSD (ssd.local)", "SSD (malha Reticulum)", "SSD (python)"]
FW_RULES += [r.replace("SSD", "Nomad").replace("ssd.local", "nomad.local") for r in FW_RULES]  # regras com o nome antigo


def _size_mb(p: Path) -> int:
    total = 0
    for dp, _, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return round(total / 1e6)


def _safe_dir(p: Path) -> bool:
    """Nunca apaga a pasta pessoal, a raiz do disco, nem algo que contenha o projeto."""
    p = p.resolve()
    home = Path.home().resolve()
    return (p.exists() and p.is_dir() and len(p.parts) >= 3 and p != home and p not in home.parents
            and not (ROOT == p or p in ROOT.parents))


def plan() -> dict:
    data, conf = config.DATA, config.CONF_DIR
    return {
        "os": "windows" if WIN else "linux",
        "data_dir": str(data), "data_mb": _size_mb(data) if data.exists() else 0, "data_ok": _safe_dir(data),
        "config_dir": str(conf), "config_ok": conf.exists() and _safe_dir(conf),
        "program_dir": str(ROOT), "venv": str(VENV),
        "venv_ok": VENV.exists() and Path(sys.prefix).resolve() == VENV.resolve(),
        "firewall": WIN,
    }


def _q(p) -> str:
    return '"' + str(p).replace('"', '') + '"'


def _windows_script(p, data, program, firewall, pids) -> str:
    out = ["@echo off", "chcp 65001 >nul", "title Desinstalando o S.S.D.", f"cd /d {_q(tempfile.gettempdir())}",
           "echo == Desinstalando o S.S.D. ==", "echo Esperando o S.S.D. fechar...", "set TENTA=0",
           ":espera"] + [f'%SystemRoot%\\System32\\tasklist.exe /FI "PID eq {x}" 2>nul | %SystemRoot%\\System32\\find.exe "{x}" >nul && (%SystemRoot%\\System32\\PING.EXE -n 2 127.0.0.1 >nul & goto espera)'
                         for x in pids] + [
           "%SystemRoot%\\System32\\taskkill.exe /IM llama-server.exe /F >nul 2>&1",
           "%SystemRoot%\\System32\\PING.EXE -n 3 127.0.0.1 >nul",  # o Windows (e o antivírus) soltam os arquivos um instante depois
           ":apagar", "set /a TENTA+=1"]
    if data and p["data_ok"]:
        out += [f"echo Apagando os dados baixados: {p['data_dir']}", f"rmdir /s /q {_q(p['data_dir'])}"]
    if data and p["config_ok"]:
        out += [f"echo Apagando a configuracao: {p['config_dir']}", f"rmdir /s /q {_q(p['config_dir'])}"]
    if program and p["venv_ok"]:
        out += [f"echo Apagando o ambiente do programa: {p['venv']}", f"rmdir /s /q {_q(p['venv'])}",
                f"rmdir /s /q {_q(ROOT / 'ssd.egg-info')} 2>nul"]
    dirs = [d for d, ok in ((p["data_dir"], data and p["data_ok"]), (p["config_dir"], data and p["config_ok"]),
                            (p["venv"], program and p["venv_ok"])) if ok]
    if dirs:  # algo preso? espera e tenta de novo (até ~20 s)
        out += ["set FALTA=", *[f"if exist {_q(d)} set FALTA=1" for d in dirs],
                "if defined FALTA if %TENTA% LSS 10 (echo   alguns arquivos ainda em uso, tentando de novo... & %SystemRoot%\\System32\\PING.EXE -n 3 127.0.0.1 >nul & goto apagar)",
                *[f"if exist {_q(d)} echo   AVISO: nao consegui apagar tudo em {d}; apague manualmente." for d in dirs]]
    if firewall:
        fw = Path(tempfile.gettempdir()) / "ssd-firewall.bat"
        fw.write_text("@echo off\r\n" + "".join(f'netsh advfirewall firewall delete rule name="{r}" >nul 2>&1\r\n' for r in FW_RULES),
                      encoding="utf-8")
        out += ["echo Removendo as liberacoes do firewall (o Windows vai pedir permissao de administrador)...",
                f"powershell -NoProfile -Command \"Start-Process -Verb RunAs -Wait -WindowStyle Hidden -FilePath '{fw}'\" "
                "|| echo   (nao autorizado: as regras ficaram; veja o README para remover depois)",
                f"del {_q(fw)} >nul 2>&1"]
    out += ["echo.", "echo Pronto. O S.S.D. foi desinstalado.",
            f"echo A pasta do projeto continua em: {p['program_dir']}",
            "echo Ela tem o codigo e os instaladores. Se nao quiser mais, apague essa pasta manualmente.",
            "echo.", "pause", '(goto) 2>nul & del "%~f0"']  # o script se apaga ao terminar
    return "\r\n".join(out) + "\r\n"


def _linux_script(p, data, program, pid) -> str:
    def q(s):
        return "'" + str(s).replace("'", "'\\''") + "'"
    out = ["#!/bin/sh", "echo '== Desinstalando o S.S.D. =='", f"while kill -0 {pid} 2>/dev/null; do sleep 1; done"]
    if data and p["data_ok"]:
        out += [f"echo 'Apagando os dados baixados: {p['data_dir']}'", f"rm -rf {q(p['data_dir'])}"]
    if data and p["config_ok"]:
        out += [f"rm -rf {q(p['config_dir'])}"]
    if program and p["venv_ok"]:
        out += [f"rm -rf {q(p['venv'])} {q(ROOT / 'ssd.egg-info')}"]
        launcher = Path.home() / ".local/bin/ssd"
        # atalhos do install.sh: só se apontam para esta instalação
        out += [f"grep -q {q(VENV)} {q(launcher)} 2>/dev/null && rm -f {q(launcher)} {q(Path.home() / '.local/share/applications/ssd.desktop')}"]
    out += [f"echo 'Pronto. A pasta do projeto continua em {p['program_dir']}; apague-a se não quiser mais.'", 'rm -f "$0"']
    return "\n".join(out) + "\n"


def run(data: bool, program: bool, firewall: bool) -> dict:
    p = plan()
    pid = os.getpid()
    d = Path(tempfile.gettempdir())
    if WIN:
        f = d / f"ssd-desinstalar-{pid}.bat"
        f.write_text(_windows_script(p, data, program, firewall and p["firewall"], [pid] + ([os.getppid()] if sys.prefix != sys.base_prefix else [])), encoding="utf-8")
        flags = subprocess.CREATE_NEW_CONSOLE
        try:  # fora do "grupo" do S.S.D., para não ser fechado junto com ele
            subprocess.Popen(["cmd", "/c", str(f)], cwd=str(d), creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, close_fds=True)
        except OSError:
            subprocess.Popen(["cmd", "/c", str(f)], cwd=str(d), creationflags=flags, close_fds=True)
    else:
        f = d / f"ssd-desinstalar-{pid}.sh"
        f.write_text(_linux_script(p, data, program, pid), encoding="utf-8")
        f.chmod(0o700)
        subprocess.Popen(["sh", str(f)], cwd=str(d), start_new_session=True, close_fds=True,
                         stdout=open(d / "ssd-desinstalar.log", "w"), stderr=subprocess.STDOUT)
    log.warning("Desinstalação pedida (dados=%s, programa=%s, firewall=%s). Encerrando o S.S.D.…", data, program, firewall)

    def bye():
        time.sleep(1.5)  # deixa a resposta chegar à tela
        try:
            from .modules import ai
            ai.stop()
        except Exception:
            pass
        logging.shutdown()  # fecha o arquivo de registro (senão o Windows não deixa apagar a pasta)
        os._exit(0)
    threading.Thread(target=bye, daemon=True).start()
    return {"ok": True, "program_dir": p["program_dir"]}
