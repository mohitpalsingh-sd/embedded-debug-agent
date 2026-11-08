# Run by modem-config.service as: /bin/sh /usr/libexec/modem-config.sh
CONF=/etc/telematics/modem.conf
echo "modem-config: reading $CONF"
if [ ! -r "$CONF" ]; then
    echo "modem-config: error: cannot open $CONF: No such file or directory" >&2
    echo "modem-config: aborting: configuration missing" >&2
    exit 1
fi
. "$CONF"
echo "modem-config: APN=${APN:-unset}, configured"
