#!/data/data/com.termux/files/usr/bin/sh
# Guarda las claves de la API de Bitget sin editar archivos y corre la prueba:
#   sh ~/bexo-scripts/telefono/bitget_claves.sh
# Pide las 3 claves de a una (se pegan con toque largo → Pegar), las guarda en ~/.subir-ordenes.env
# reemplazando las anteriores si había, y después corre bitget_hitos.py --probar.
ENV=~/.subir-ordenes.env
touch "$ENV"

pedir() {
  valor=""
  while [ -z "$valor" ]; do
    printf '%s' "$1: "
    read -r valor
    valor=$(printf '%s' "$valor" | tr -d ' \r\t')
  done
}

echo "Pegá cada clave y tocá Enter."
pedir "API Key"; KEY=$valor
pedir "Secret Key"; SECRET=$valor
pedir "Contraseña (passphrase) que elegiste"; PASS=$valor

grep -v '^BITGET_' "$ENV" > "$ENV.tmp"
printf 'BITGET_KEY=%s\nBITGET_SECRET=%s\nBITGET_PASSPHRASE=%s\n' "$KEY" "$SECRET" "$PASS" >> "$ENV.tmp"
mv "$ENV.tmp" "$ENV"
chmod 600 "$ENV"
echo "✅ Claves guardadas. Probando Bitget…"
python ~/bexo-scripts/bitget_hitos.py --probar
