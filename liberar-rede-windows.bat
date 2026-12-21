@echo off
chcp 65001 >nul
rem Libera no Firewall do Windows as portas do S.S.D., para celulares e outros PCs da rede acessarem.
rem Uso: liberar-rede-windows.bat [porta]   (padrao 8765)
set "PORT=%~1"
if "%PORT%"=="" set "PORT=8765"

net session >nul 2>&1
if errorlevel 1 (
  echo Pedindo permissao de administrador...
  powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0' -ArgumentList '%PORT%'"
  exit /b
)

echo == S.S.D.: liberando a rede no Firewall do Windows ==
rem Regras com o nome antigo do projeto (antes de S.S.D.)
for %%R in ("Nomad (web)" "Nomad (https)" "Nomad (nomad.local)" "Nomad (malha Reticulum)" "Nomad (python)") do netsh advfirewall firewall delete rule name=%%R >nul 2>&1
for %%R in ("SSD (web)" "SSD (ssd.local)" "SSD (malha Reticulum)") do netsh advfirewall firewall delete rule name=%%R >nul 2>&1

rem Pagina do SSD (celular e outros PCs)
netsh advfirewall firewall add rule name="SSD (web)" dir=in action=allow protocol=TCP localport=%PORT% profile=any >nul
if errorlevel 1 (echo Falha ao criar a regra da pagina. & pause & exit /b 1)
rem Pagina segura (https), necessaria para o GPS do celular
netsh advfirewall firewall delete rule name="SSD (https)" >nul 2>&1
netsh advfirewall firewall add rule name="SSD (https)" dir=in action=allow protocol=TCP localport=8443 profile=any >nul
rem Nome ssd.local (mDNS)
netsh advfirewall firewall add rule name="SSD (ssd.local)" dir=in action=allow protocol=UDP localport=5353 profile=any >nul
rem Malha Reticulum por Wi-Fi/cabo (AutoInterface: descoberta 29716, dados 42671)
netsh advfirewall firewall add rule name="SSD (malha Reticulum)" dir=in action=allow protocol=UDP localport=29716,42671 profile=any >nul

rem Se alguem clicou "Cancelar" no aviso do Windows na primeira vez que o S.S.D. abriu, o Windows criou regras
rem "python.exe - Bloquear". Bloqueio vence liberacao: sem remove-las, nada acima funciona.
echo Procurando bloqueios do Python do S.S.D. ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d='%~dp0'; $progs=@((Join-Path $d '.venv\Scripts\python.exe'),(Join-Path $d '.venv\Scripts\pythonw.exe')); $cfg=Join-Path $d '.venv\pyvenv.cfg'; if(Test-Path $cfg){ $h=((Get-Content $cfg | Where-Object { $_ -match '^\s*home\s*=' }) -replace '^\s*home\s*=\s*','').Trim(); if($h){ $progs+=(Join-Path $h 'python.exe'),(Join-Path $h 'pythonw.exe') } }; Get-NetFirewallApplicationFilter | Where-Object { $progs -contains $_.Program } | Get-NetFirewallRule | Where-Object { $_.Action -eq 'Block' -and $_.Direction -eq 'Inbound' } | ForEach-Object { Write-Host ('  removendo bloqueio: ' + $_.DisplayName + ' (' + $_.Profile + ')'); Remove-NetFirewallRule -Name $_.Name }; Remove-NetFirewallRule -DisplayName 'SSD (python)' -ErrorAction SilentlyContinue; foreach($p in $progs){ if(Test-Path $p){ New-NetFirewallRule -DisplayName 'SSD (python)' -Direction Inbound -Action Allow -Program $p -Profile Any | Out-Null; Write-Host ('  liberado: ' + $p) } }"

echo.
echo Pronto. Liberadas: TCP %PORT% (pagina), TCP 8443 (pagina segura, GPS do celular), UDP 5353 (ssd.local), UDP 29716 e 42671 (malha).
echo No celular, conectado ao mesmo Wi-Fi, abra o endereco mostrado na tela inicial do S.S.D.
echo Para desfazer: netsh advfirewall firewall delete rule name="SSD (web)"  (e as outras: "SSD (https)", "SSD (ssd.local)", "SSD (malha Reticulum)", "SSD (python)")
pause
