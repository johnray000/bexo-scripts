#!/data/data/com.termux/files/usr/bin/sh
# Lo corre el botón 👎 VER NEGATIVOS de la ficha de Bybit (bybit_contraparte.py): abre el perfil de la contraparte en el
# navegador. termux-open-url desde una notificación no abre nada (Android no deja abrir pantallas desde atrás), así que
# va por ADB como los otros botones; en Chrome para que no lo agarre la app de Bybit, que no muestra los reviews.
URL="$1"
date "+%d/%m %H:%M ver negativos $URL" >> ~/alerta.log
adb shell cmd statusbar collapse >/dev/null 2>&1
OUT=$(adb shell am start -a android.intent.action.VIEW -d "'$URL'" -p com.android.chrome 2>&1)
case "$OUT" in *rror*|"") OUT=$(adb shell am start -a android.intent.action.VIEW -d "'$URL'" 2>&1) ;; esac
echo "$OUT" >> ~/alerta.log
case "$OUT" in *rror*|"") termux-open-url "$URL" ;; esac
