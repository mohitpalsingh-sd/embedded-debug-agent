# Shared settings for the Raspberry Pi 3B+ lab scripts. Override any of them in the environment.
YOCTO="${YOCTO:-/media/new_partition/yocto}"
BUILD_DIR="${BUILD_DIR:-build-rpi}"
IMAGE="${IMAGE:-eda-lab-image}"
MACHINE_NAME="${MACHINE_NAME:-raspberrypi3-64}"
LAYER="${LAYER:-$YOCTO/meta-eda-lab}"
SLOTS="${SLOTS:-$YOCTO/slots}"
LOGS="${LOGS:-$YOCTO/logs}"
TTY="${TTY:-/dev/ttyUSB0}"
BAUD="${BAUD:-115200}"
DEPLOY="$YOCTO/$BUILD_DIR/tmp/deploy/images/$MACHINE_NAME"
WIC="$DEPLOY/$IMAGE-$MACHINE_NAME.rootfs.wic.bz2"
WIC_BMAP="$DEPLOY/$IMAGE-$MACHINE_NAME.rootfs.wic.bmap"
GOLDEN_WIC="$SLOTS/rpi3-golden.wic.bz2"
GOLDEN_BMAP="$SLOTS/rpi3-golden.wic.bmap"

yocto_env() {
    [ "${EDA_SKIP_POKY:-0}" = 1 ] && return 0   # tests only
    cd "$YOCTO" || exit 1
    # shellcheck disable=SC1091
    source poky/oe-init-build-env "$BUILD_DIR" >/dev/null
}

# check_card DEVICE: refuse anything that is not plainly a removable SD card. Writing the wrong disk destroys it.
check_card() {
    local dev="$1" name
    case "$dev" in
        /dev/sd[a-z]|/dev/mmcblk[0-9]) ;;
        /dev/nvme*) echo "refusing $dev: that is an internal NVMe disk, not an SD card" >&2; return 2 ;;
        /dev/sd[a-z][0-9]*|/dev/mmcblk[0-9]p[0-9]*) echo "refusing $dev: give the whole card (e.g. /dev/sda), not a partition" >&2; return 2 ;;
        *) echo "refusing $dev: expected /dev/sdX or /dev/mmcblkN" >&2; return 2 ;;
    esac
    [ -b "$dev" ] || { echo "refusing $dev: no such block device (is the card reader plugged in?)" >&2; return 2; }
    name="$(basename "$dev")"
    local rm tran size_gib
    rm="$(cat "/sys/block/$name/removable" 2>/dev/null || echo 0)"
    tran="$(lsblk -dno TRAN "$dev" 2>/dev/null | tr -d ' ')"
    size_gib=$(( $(cat "/sys/block/$name/size" 2>/dev/null || echo 0) / 2097152 ))
    if [ "$rm" != 1 ] && [ "$tran" != usb ] && [ "${name#mmcblk}" = "$name" ]; then
        echo "refusing $dev: not removable and not on USB" >&2; return 2
    fi
    if [ "$size_gib" -gt 256 ]; then
        echo "refusing $dev: ${size_gib} GiB is larger than any SD card this lab uses" >&2; return 2
    fi
    lsblk -o NAME,SIZE,RM,TRAN,MODEL,MOUNTPOINTS "$dev" >&2
    printf 'This erases %s. Type the device name to continue: ' "$dev" >&2
    local answer; read -r answer
    [ "$answer" = "$dev" ] || { echo "not confirmed; nothing written" >&2; return 2; }
}

# write_card IMAGE BMAP DEVICE
write_card() {
    sudo umount "$3"?* 2>/dev/null || true
    sudo umount "$3"p?* 2>/dev/null || true
    sudo bmaptool copy --bmap "$2" "$1" "$3"
    sync
    sudo eject "$3" 2>/dev/null || true
    echo "flash: $1 -> $3; move the card to the Pi"
}
