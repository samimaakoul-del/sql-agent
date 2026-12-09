@echo off
rem Lanceur SQL Agent : double-clic pour tout lancer, ou  lancer.bat -Arreter  pour tout arreter.
rem -ExecutionPolicy Bypass ne vaut que pour ce script, la configuration de Windows n'est pas modifiee.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0lancer.ps1" %*
echo.
pause
