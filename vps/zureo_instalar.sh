#!/bin/bash
# Instala y prueba la exploración de Zureo Lite en el VPS (no emite nada). Se puede correr las veces que haga falta.
#   bash <(curl -s https://raw.githubusercontent.com/johnray000/bexo-scripts/main/vps/zureo_instalar.sh)
# Usa el mismo entorno de Playwright que MiDinero (vps/midinero_instalar.sh); si no está, lo instala.
set -e
REPO=~/bexo-scripts
VENV=~/venv-md
[ -x /opt/venv-md/bin/python ] && VENV=/opt/venv-md
ENVF=~/.subir-ordenes.env

echo "== 1/3 Scripts y Playwright"
if [ ! -x "$VENV/bin/playwright" ]; then
  echo "Falta Playwright: lo instala el instalador de MiDinero (te va a pedir los datos de MiDinero si no están)."
  bash <(curl -s https://raw.githubusercontent.com/johnray000/bexo-scripts/main/vps/midinero_instalar.sh)
fi
if [ -d "$REPO/.git" ]; then git -C "$REPO" pull -q; else git clone -q https://github.com/johnray000/bexo-scripts.git "$REPO"; fi

echo "== 2/3 Datos de Zureo Lite"
touch "$ENVF"
chmod 600 "$ENVF"
if ! grep -q '^ZUREO_URL=' "$ENVF"; then
  read -r -p "Dirección donde entrás a Zureo Lite (copiala del navegador): " Z_URL
  echo "ZUREO_URL=$Z_URL" >> "$ENVF"
fi
if ! grep -q '^ZUREO_EMPRESA=' "$ENVF"; then
  read -r -p "Código de empresa de Zureo (el primer campo de la pantalla de entrada): " Z_EMP
  echo "ZUREO_EMPRESA=$Z_EMP" >> "$ENVF"
fi
if ! grep -q '^ZUREO_USUARIO=' "$ENVF"; then
  read -r -p "Usuario o email de Zureo: " Z_USR
  echo "ZUREO_USUARIO=$Z_USR" >> "$ENVF"
fi
if ! grep -q '^ZUREO_CLAVE=' "$ENVF"; then
  read -r -s -p "Contraseña de Zureo (no se ve al escribir): " Z_CLAVE
  echo
  echo "ZUREO_CLAVE=$Z_CLAVE" >> "$ENVF"
fi
echo "Guardado en $ENVF (solo lo puede leer tu usuario)"

echo "== 3/3 Entrando a Zureo (solo mira)"
"$VENV/bin/python" "$REPO/facturacion/zureo.py" --explorar

echo
echo "Listo."
