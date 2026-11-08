SUMMARY = "Simulated modem configuration step: reads /etc/telematics/modem.conf"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://modem-config.sh file://modem.conf file://modem-config.service"
S = "${WORKDIR}"

inherit systemd
SYSTEMD_SERVICE:${PN} = "modem-config.service"
SYSTEMD_AUTO_ENABLE = "enable"

do_install() {
    install -d ${D}${libexecdir} ${D}${sysconfdir}/telematics ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/modem-config.sh ${D}${libexecdir}/modem-config.sh
    install -m 0644 ${WORKDIR}/modem.conf ${D}${sysconfdir}/telematics/modem.conf
    install -m 0644 ${WORKDIR}/modem-config.service ${D}${systemd_system_unitdir}/modem-config.service
}

FILES:${PN} += "${libexecdir}/modem-config.sh ${systemd_system_unitdir}/modem-config.service"
