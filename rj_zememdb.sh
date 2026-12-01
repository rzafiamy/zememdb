#!/usr/bin/env sh
# rj_zememdb.sh : lance zememdb (Linux / macOS).
#   ./rj_zememdb.sh                      serveur MCP stdio (pour Claude, Copilot…)
#   ./rj_zememdb.sh search "requête"     n'importe quelle commande CLI (voir --help)
# Dossier des souvenirs : $ZEMEMDB_DIR, sinon ~/.zememdb (ou --dir DOSSIER).
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PY=$(command -v python3 || command -v python) || { echo "zememdb : Python 3.9+ introuvable" >&2; exit 127; }
export PYTHONUTF8=1 PYTHONUNBUFFERED=1
exec "$PY" "$HERE/zememdb.py" "$@"
