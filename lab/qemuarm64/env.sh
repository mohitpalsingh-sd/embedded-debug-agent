# Shared settings for the qemuarm64 lab scripts. Override any of them in the environment.
YOCTO="${YOCTO:-/media/new_partition/yocto}"
BUILD_DIR="${BUILD_DIR:-build-qemu}"
IMAGE="${IMAGE:-eda-lab-image}"
MACHINE_NAME="${MACHINE_NAME:-qemuarm64}"
LAYER="${LAYER:-$YOCTO/meta-eda-lab}"
SLOTS="${SLOTS:-$YOCTO/slots}"
LOGS="${LOGS:-$YOCTO/logs}"
DEPLOY="$YOCTO/$BUILD_DIR/tmp/deploy/images/$MACHINE_NAME"
ROOTFS="$DEPLOY/$IMAGE-$MACHINE_NAME.rootfs.ext4"
QEMUBOOT="$DEPLOY/$IMAGE-$MACHINE_NAME.qemuboot.conf"

yocto_env() {
    cd "$YOCTO" || exit 1
    # shellcheck disable=SC1091
    source poky/oe-init-build-env "$BUILD_DIR" >/dev/null
}
