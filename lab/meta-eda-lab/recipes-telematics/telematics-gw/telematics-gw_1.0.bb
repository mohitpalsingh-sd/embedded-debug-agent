SUMMARY = "Simulated telematics gateway daemon"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://telematics-gw.c file://telematics-gw.service"
S = "${WORKDIR}"

inherit systemd
SYSTEMD_SERVICE:${PN} = "telematics-gw.service"
SYSTEMD_AUTO_ENABLE = "enable"

do_compile() {
    ${CC} ${CFLAGS} ${LDFLAGS} -o telematics-gw telematics-gw.c
}

do_install() {
    install -d ${D}${bindir} ${D}${systemd_system_unitdir}
    install -m 0755 telematics-gw ${D}${bindir}/telematics-gw
    install -m 0644 ${WORKDIR}/telematics-gw.service ${D}${systemd_system_unitdir}/telematics-gw.service
}

FILES:${PN} += "${systemd_system_unitdir}/telematics-gw.service"
