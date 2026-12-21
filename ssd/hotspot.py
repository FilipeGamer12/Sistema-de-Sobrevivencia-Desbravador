"""Compartilhar a internet desta estação por Wi-Fi (ponto de acesso / "hotspot").
Funciona quando a estação tem internet por outro caminho (cabo, celular por USB…) e tem uma placa Wi-Fi livre.
Quem conectar nessa rede Wi-Fi (celulares, outras estações S.S.D.) recebe internet e também enxerga este S.S.D.
- Windows 10/11: o "Hotspot Móvel" do sistema, ligado pela API do Windows (sem precisar de administrador).
- Linux: NetworkManager (nmcli device wifi hotspot).
A malha (Reticulum) não carrega internet: por LoRa ela é lenta demais. Ela só avisa as outras estações que esta
estação está compartilhando, e com qual nome de rede."""
import json
import logging
import secrets
import shutil
import socket
import subprocess

from . import config

log = logging.getLogger("ssd.internet")

# PowerShell 5.1 chamando a API do Windows (NetworkOperatorTetheringManager), que é a mesma do "Hotspot Móvel"
_PS_HEAD = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskG = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$asTaskA = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and !$_.IsGenericMethod })[0]
function Await($op, $type) { $t = $asTaskG.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
function AwaitA($op) { $t = $asTaskA.Invoke($null, @($op)); $t.Wait(-1) | Out-Null }
$null = [Windows.Networking.Connectivity.NetworkInformation, Windows.Networking.Connectivity, ContentType = WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager, Windows.Networking.NetworkOperators, ContentType = WindowsRuntime]
$prof = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
$out = @{ internet = [bool]$prof; via = $(if ($prof) { $prof.ProfileName } else { '' }); capable = $false; state = 'off'; clients = 0; max = 0; ssid = ''; error = '' }
if ($prof) {
  $cap = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::GetTetheringCapabilityFromConnectionProfile($prof)
  $out.capable = ($cap.ToString() -eq 'Enabled')
  if (-not $out.capable) { $out.error = $cap.ToString() }
  else {
    $tm = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($prof)
"""
_PS_TAIL = r"""
    $out.state = $(if ($tm.TetheringOperationalState.ToString() -eq 'On') { 'on' } else { 'off' })
    $out.clients = $tm.ClientCount; $out.max = $tm.MaxClientCount
    $out.ssid = $tm.GetCurrentAccessPointConfiguration().Ssid
  }
}
$out | ConvertTo-Json -Compress
"""
_PS_ACTIONS = {
    "status": "",
    "on": r"""
    $cfg = $tm.GetCurrentAccessPointConfiguration()
    $cfg.Ssid = $env:SSD_SSID; $cfg.Passphrase = $env:SSD_PASS
    AwaitA ($tm.ConfigureAccessPointAsync($cfg))
    $r = Await ($tm.StartTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
    if ($r.Status.ToString() -ne 'Success') { $out.error = $r.Status.ToString() + ' ' + $r.AdditionalErrorMessage }
""",
    "off": r"""
    $r = Await ($tm.StopTetheringAsync()) ([Windows.Networking.NetworkOperators.NetworkOperatorTetheringOperationResult])
    if ($r.Status.ToString() -ne 'Success') { $out.error = $r.Status.ToString() + ' ' + $r.AdditionalErrorMessage }
""",
}
_WIN_ERR = {"DisabledByHardwareLimitation": "A placa Wi-Fi deste computador não consegue criar uma rede",
            "DisabledByGroupPolicy": "O compartilhamento foi bloqueado pelo administrador deste Windows",
            "DisabledByOperator": "A operadora bloqueia o compartilhamento desta conexão",
            "DisabledBySku": "Esta edição do Windows não permite o compartilhamento",
            "DisabledBySystemCapability": "O Windows não permite o compartilhamento neste computador",
            "WiFiDeviceOff": "O Wi-Fi está desligado: ligue o Wi-Fi do computador",
            "EntitlementCheck": "A operadora não liberou o compartilhamento desta conexão",
            "OperationInProgress": "O Windows ainda está ligando ou desligando a rede; tente de novo em alguns segundos",
            "NetworkLimitedConnectivity": "A internet deste computador está limitada",
            "DisabledDueToUnknownCause": "O Windows não permitiu o compartilhamento (motivo desconhecido)"}


def settings():
    cfg = config.load()
    ssid = cfg.get("hotspot_ssid") or ("SSD-" + "".join(c for c in (cfg.get("mesh_name") or "Estacao") if c.isalnum())[:20])
    pw = cfg.get("hotspot_pass")
    if not pw:
        pw = secrets.token_urlsafe(9)[:10]
        config.update({"hotspot_pass": pw})
    return ssid, pw


def internet_ok(timeout=3) -> bool:
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 53), timeout).close()
            return True
        except OSError:
            continue
    return False


def _win(action, ssid="", pw=""):
    env = {**__import__("os").environ, "SSD_SSID": ssid, "SSD_PASS": pw}
    ps = _PS_HEAD + _PS_ACTIONS[action] + _PS_TAIL
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise RuntimeError((p.stderr or p.stdout or "PowerShell não respondeu").strip()[-300:])
    e = out.get("error") or ""
    out["error"] = next((v for k, v in _WIN_ERR.items() if k in e), e)
    return out


def _nm(args):
    # LC_ALL=C: estados sempre em inglês ("connected", "disconnected"), qualquer que seja o idioma do sistema
    return subprocess.run(["nmcli", "-t"] + args, capture_output=True, text=True, errors="replace", timeout=40,
                          env={**__import__("os").environ, "LC_ALL": "C"})


def _linux(action, ssid="", pw=""):
    out = {"internet": internet_ok(), "via": "", "capable": False, "state": "off", "clients": 0, "max": 0, "ssid": "", "error": ""}
    if not shutil.which("nmcli"):
        out["error"] = "Precisa do NetworkManager (nmcli) para criar a rede Wi-Fi"
        return out
    devs = [l.split(":") for l in _nm(["-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]).stdout.splitlines()]
    wifi = [d for d in devs if len(d) >= 4 and d[1] == "wifi"]
    hot = [d for d in wifi if d[3] == "SSD-hotspot"]
    free = [d for d in wifi if d[2] in ("disconnected", "desconectado") ]
    out["via"] = next((d[3] for d in devs if len(d) >= 4 and d[1] in ("ethernet", "gsm") and d[2].startswith("connected")), "")
    out["capable"] = bool(hot or free)
    if not out["capable"]:
        out["error"] = "Sem placa Wi-Fi livre (a única está conectada a outra rede)" if wifi else "Nenhuma placa Wi-Fi encontrada"
    if action == "on" and free and not hot:
        r = _nm(["device", "wifi", "hotspot", "ifname", free[0][0], "con-name", "SSD-hotspot", "ssid", ssid, "password", pw])
        if r.returncode:
            out["error"] = (r.stderr or r.stdout).strip()[-300:]
        else:
            hot = [free[0]]
    if action == "off" and hot:
        _nm(["connection", "down", "SSD-hotspot"]); hot = []
    out["state"] = "on" if hot else "off"
    out["ssid"] = ssid if hot else ""
    return out


def run(action):
    ssid, pw = settings()
    try:
        out = (_win if config.WINDOWS else _linux)(action, ssid, pw)
    except Exception as e:  # noqa — PowerShell ausente, nmcli travado…
        log.warning("Internet compartilhada: %s falhou (%s)", action, e)
        out = {"internet": internet_ok(), "capable": False, "state": "off", "error": str(e)}
    out.update(ssid=out.get("ssid") or ssid, password=pw)
    if action in ("on", "off") and not out.get("error"):
        log.info("Internet compartilhada %s (rede Wi-Fi %s)", "ligada" if out.get("state") == "on" else "desligada", ssid)
    return out
