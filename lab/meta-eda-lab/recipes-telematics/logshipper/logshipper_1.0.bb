SUMMARY = "Simulated log shipper with a configurable in-memory buffer"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://logshipper.c file://logshipper.conf file://logshipper.service"
S = "${WORKDIR}"

inherit systemd
SYSTEMD_SERVICE:${PN} = "logshipper.service"
SYSTEMD_AUTO_ENABLE = "enable"

do_compile() {
    ${CC} ${CFLAGS} ${LDFLAGS} -o logshipper logshipper.c
}

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir} ${D}${systemd_system_unitdir}
    install -m 0755 logshipper ${D}${bindir}/logshipper
    install -m 0644 ${WORKDIR}/logshipper.conf ${D}${sysconfdir}/logshipper.conf
    install -m 0644 ${WORKDIR}/logshipper.service ${D}${systemd_system_unitdir}/logshipper.service
}

FILES:${PN} += "${systemd_system_unitdir}/logshipper.service"
