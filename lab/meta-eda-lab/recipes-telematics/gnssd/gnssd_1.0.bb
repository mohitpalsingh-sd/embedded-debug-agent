SUMMARY = "Simulated GNSS daemon"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://gnssd.c file://gnssd.conf file://gnssd.service"
S = "${WORKDIR}"

inherit systemd
SYSTEMD_SERVICE:${PN} = "gnssd.service"
SYSTEMD_AUTO_ENABLE = "enable"

do_compile() {
    ${CC} ${CFLAGS} ${LDFLAGS} -o gnssd gnssd.c
}

do_install() {
    install -d ${D}${bindir} ${D}${sysconfdir} ${D}${systemd_system_unitdir}
    install -m 0755 gnssd ${D}${bindir}/gnssd
    install -m 0644 ${WORKDIR}/gnssd.conf ${D}${sysconfdir}/gnssd.conf
    install -m 0644 ${WORKDIR}/gnssd.service ${D}${systemd_system_unitdir}/gnssd.service
}

FILES:${PN} += "${systemd_system_unitdir}/gnssd.service"
