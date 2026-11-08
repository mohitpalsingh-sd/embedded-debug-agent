# Shared settings for the qemuarm64 lab scripts. Override any of them in the environment.
YOCTO="${YOCTO:-/media/new_partition/yocto}"
BUILD_DIR="${BUILD_DIR:-build-qemu}"
IMAGE="${IMAGE:-eda-lab-image}"
MACHINE_NAME="${MACHINE_NAME:-qemuarm64}"
LAYER="${LAYER:-$YOCTO/meta-eda-lab}"
SLOTS="${SLOTS:-$YOCTO/slots}"
LOGS="${LOGS:-$YOCTO/logs}"
DEPLOY="$YOCTO/$BUILD_DIR/tmp/deploy/images/$MACHINE_NAME"
# Yocto 4.2 and later add ".rootfs" to deployed image names; older releases did not. Take whichever exists.
first_existing() { for f in "$@"; do [ -e "$f" ] && { echo "$f"; return 0; }; done; echo "$1"; }
ROOTFS="$(first_existing "$DEPLOY/$IMAGE-$MACHINE_NAME.rootfs.ext4" "$DEPLOY/$IMAGE-$MACHINE_NAME.ext4")"
QEMUBOOT="$(first_existing "$DEPLOY/$IMAGE-$MACHINE_NAME.rootfs.qemuboot.conf" "$DEPLOY/$IMAGE-$MACHINE_NAME.qemuboot.conf")"

KERNEL="$DEPLOY/Image"

# A slot is a folder holding everything one boot needs: root filesystem, boot settings and kernel.
# runqemu looks for the kernel next to the boot settings file, and only accepts a root filesystem
# whose file name contains "-image-".
SLOT_DIR="$SLOTS/current"
GOLDEN_DIR="$SLOTS/golden"
SLOT_ROOTFS="$SLOT_DIR/eda-lab-image-current.ext4"
SLOT_QB="$SLOT_DIR/eda-lab-image-current.qemuboot.conf"
SLOT_KERNEL="$SLOT_DIR/Image"

yocto_env() {
    [ "${EDA_SKIP_POKY:-0}" = 1 ] && return 0   # tests only
    cd "$YOCTO" || exit 1
    # shellcheck disable=SC1091
    source poky/oe-init-build-env "$BUILD_DIR" >/dev/null
}
