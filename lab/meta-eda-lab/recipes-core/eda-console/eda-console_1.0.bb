SUMMARY = "Forward the systemd journal to the serial console"
DESCRIPTION = "By default systemd keeps service output and its own failure details in the journal only. This \
makes a serial capture contain what journalctl -b would show, as many embedded images do."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://10-eda-console.conf"
S = "${WORKDIR}"

inherit allarch

do_install() {
    install -d ${D}${sysconfdir}/systemd/journald.conf.d
    install -m 0644 ${WORKDIR}/10-eda-console.conf ${D}${sysconfdir}/systemd/journald.conf.d/10-eda-console.conf
}

FILES:${PN} += "${sysconfdir}/systemd/journald.conf.d/10-eda-console.conf"
