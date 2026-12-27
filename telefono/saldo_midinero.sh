#!/data/data/com.termux/files/usr/bin/sh
# Muestra el saldo de MiDinero desde el teléfono: prende el túnel (MiDinero solo deja entrar desde Uruguay)
# y le pide al VPS que entre a la web y lea el saldo con facturacion/midinero.py --saldo. Solo lee, no mueve plata.
# Usa VPS_SSH de ~/.subir-ordenes.env.
DIR=/data/data/com.termux/files/home/bexo-scripts
VPS=$(grep '^VPS_SSH=' ~/.subir-ordenes.env 2>/dev/null | cut -d= -f2)
[ -n "$VPS" ] || { echo "❌ Falta VPS_SSH en ~/.subir-ordenes.env"; exit 2; }
sh "$DIR/telefono/tunel_vps.sh"
echo "Entrando a MiDinero (tarda 1 o 2 minutos)..."
ssh -o BatchMode=yes -o ConnectTimeout=20 -o StrictHostKeyChecking=accept-new -o LogLevel=ERROR "$VPS" \
  'git -C ~/bexo-scripts pull -q; ~/venv-md/bin/python ~/bexo-scripts/facturacion/midinero.py --saldo 2>&1 | tail -n 25'
