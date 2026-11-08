SUMMARY = "EDA lab image: core-image-minimal plus five simulated telematics services"
LICENSE = "MIT"

require recipes-core/images/core-image-minimal.bb

IMAGE_INSTALL:append = " eda-console modem-config telematics-gw gnssd logshipper data-mount"
