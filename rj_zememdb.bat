@echo off
rem rj_zememdb.bat : lance zememdb (Windows).
rem   rj_zememdb.bat                     serveur MCP stdio (pour Claude, Copilot...)
rem   rj_zememdb.bat search "requete"    nimporte quelle commande CLI (voir --help)
rem Dossier des souvenirs : %ZEMEMDB_DIR%, sinon %USERPROFILE%\.zememdb (ou --dir DOSSIER).
setlocal
set "HERE=%~dp0"
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1
where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -3 "%HERE%zememdb.py" %*
) else (
  python "%HERE%zememdb.py" %*
)
exit /b %ERRORLEVEL%
