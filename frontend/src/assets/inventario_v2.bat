@echo off
chcp 65001 >nul
title Diagnostico de Hardware

rem Arquivo de saida: mesma pasta do .bat, nome = computador + data/hora
for /f %%d in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd_HHmm"') do set "DATAHORA=%%d"
set "ARQUIVO=%~dp0%COMPUTERNAME%_%DATAHORA%.txt"

echo Coletando informacoes, aguarde...
call :coleta > "%ARQUIVO%" 2>&1

type "%ARQUIVO%"
echo.
echo Arquivo salvo em: %ARQUIVO%
pause
exit /b

:coleta
echo ==================================================
echo              INFORMACOES DE HARDWARE
echo ==================================================
echo Computador: %COMPUTERNAME%
echo Usuario:    %USERDOMAIN%\%USERNAME%
powershell -NoProfile -Command "'Data/hora:  ' + (Get-Date -Format 'dd/MM/yyyy HH:mm:ss')"
echo.

echo [PROCESSADOR]
powershell -NoProfile -Command "Get-CimInstance Win32_Processor | Select-Object -ExpandProperty Name"
echo.

echo [MEMORIA RAM]
powershell -NoProfile -Command "$tipos = @{20='DDR'; 21='DDR2'; 24='DDR3'; 26='DDR4'; 34='DDR5'}; $ram = Get-CimInstance Win32_PhysicalMemory; $ram | ForEach-Object { $t = if ($tipos.ContainsKey([int]$_.SMBIOSMemoryType)) { $tipos[[int]$_.SMBIOSMemoryType] } else { 'Desconhecido' }; '{0} GB - Tipo: {1} - Velocidade: {2} MHz' -f [math]::Round($_.Capacity / 1GB, 2), $t, $_.Speed }; 'Total: {0} GB' -f [math]::Round(($ram | Measure-Object Capacity -Sum).Sum / 1GB, 2)"
echo.

echo [ARMAZENAMENTO]
powershell -NoProfile -Command "Get-PhysicalDisk | ForEach-Object { '{0} | Tipo: {1} ({2}) | Tamanho: {3} GB' -f $_.FriendlyName, $_.MediaType, $_.BusType, [math]::Round($_.Size / 1GB, 2) }"
echo.

echo [REDE]
powershell -NoProfile -Command "Get-NetAdapter | Where-Object { $_.Status -eq 'Up' -and $_.HardwareInterface -eq $true } | ForEach-Object { $mac = ($_.MacAddress -replace '[^0-9A-Fa-f]', '').ToUpper() -replace '(.{2})(?=.)', '$1:'; $ip = (Get-NetIPAddress -InterfaceIndex $_.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Select-Object -First 1).IPAddress; if (-not $ip) { $ip = 'Sem IPv4' }; '{0} | IP: {1} | MAC: {2}' -f $_.Name, $ip, $mac }"
echo.

echo ==================================================
exit /b