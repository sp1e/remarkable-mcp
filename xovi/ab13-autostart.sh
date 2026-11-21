#!/bin/sh
# AB13: startar Xovi efter en omstart av plattan. Installeras och tas bort med remarkable-xovi-autostart.
#
# Spärrarna:
# 1. Xovi startar bara på en version av plattans OS som Xovi är provat på: PROVAD, eller en rad i filen provade,
#    som remarkable-xovi-autostart godkann skriver när Xovi kör stabilt. En OS-uppdatering byter dessutom
#    rotpartitionen, så enheten ab13-xovi.service försvinner med den.
# 2. Finns spärrfilen startar ingenting. remarkable-xovi-autostart slapp tar bort den.
# 3. Kraschvakten: kör appen inte stabilt med Xovi efter 30 sekunder återställs originalet och spärren sätts.
#    Blev förra försöket aldrig klart (plattan startade om mitt i) sätts spärren utan nytt försök.
#
# Variablerna AB13_* finns bara för testerna.

X=${AB13_XOVI:-/home/root/xovi}
OS_RELEASE=${AB13_OS_RELEASE:-/etc/os-release}
PROC=${AB13_PROC:-/proc}
VANTA=30
PROVAD=3.29.1.0
PROVADE=$X/provade
SPARR=$X/ingen-autostart
FORSOK=$X/autostart-forsok
DROPIN=/etc/systemd/system/xochitl.service.d

logg() { echo "ab13-autostart: $*"; }

sparra() {
    logg "$1"
    echo "$(date '+%Y-%m-%d %H:%M:%S') $1" > "$SPARR"
    sync
}

stabil() {
    p=$(pidof xochitl | cut -d' ' -f1)
    [ -n "$p" ] || return 1
    tr '\0' '\n' < "$PROC/$p/environ" | grep -q '^LD_PRELOAD=.*xovi\.so' || return 1
    systemctl is-active -q xochitl || return 1
    [ "$(systemctl show -p NRestarts --value xochitl)" = 0 ]
}

version=$(. "$OS_RELEASE"; echo "$IMG_VERSION")
if [ "$version" != "$PROVAD" ] && ! grep -qxF "$version" "$PROVADE" 2>/dev/null; then
    logg "plattan kör $version, Xovi är provat på $PROVAD: startar inte"
    exit 0
fi
if [ -e "$SPARR" ]; then
    logg "spärren $SPARR finns: startar inte"
    exit 0
fi
if [ -e "$FORSOK" ]; then
    rm -f "$FORSOK"
    sparra "förra försöket blev aldrig klart: startar inte"
    exit 0
fi

date > "$FORSOK"
sync
"$X/start"
sleep "$VANTA"

if stabil; then
    rm -f "$FORSOK"
    sync
    logg "Xovi körs"
    exit 0
fi

sparra "appen körde inte stabilt med Xovi efter $VANTA s: originalet är återställt"
umount "$DROPIN" 2>/dev/null
systemctl daemon-reload
systemctl reset-failed xochitl
systemctl restart xochitl
rm -f "$FORSOK"
sync
