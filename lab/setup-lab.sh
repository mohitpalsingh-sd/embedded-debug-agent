#!/usr/bin/env bash
# One-time lab setup, run on the build host from this folder:
#   1. copy meta-eda-lab into its own git repository: a healthy "golden" branch plus one branch per fault,
#      each fault a real bug in the source;
#   2. add the layer to the qemuarm64 build and give QEMU 512 MB of memory.
# EDA_SKIP_POKY=1 skips step 2 (used by the tests).
set -eo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
. "$HERE/qemuarm64/env.sh"
if [ -e "$LAYER" ]; then echo "setup: $LAYER already exists; move it away to start over" >&2; exit 1; fi
cp -r "$HERE/meta-eda-lab" "$LAYER"
cd "$LAYER"
git init -q
git checkout -q -b golden
GIT="git -c user.name=eda-lab -c user.email=eda-lab@localhost"
$GIT add -A
$GIT commit -qm "golden: all five services healthy"

edit() {  # edit FILE SED-ARGS...: in-place edit that works with GNU sed (Linux) and BSD sed (macOS)
    local file="$1"; shift
    sed "$@" "$file" > "$file.eda-tmp" && mv "$file.eda-tmp" "$file"
}

fault() {  # fault NAME MESSAGE COMMAND...
    local name="$1" msg="$2"; shift 2
    git checkout -q -b "fault/$name" golden
    "$@"
    if git diff --quiet; then echo "setup: fault $name changed nothing" >&2; exit 1; fi
    $GIT commit -qam "fault/$name: $msg"
    git checkout -q golden
}
R=recipes-telematics
fault missing-modem-conf "the recipe no longer installs modem.conf" \
    edit "$R/modem-config/modem-config_1.0.bb" '/modem.conf ${D}/d'
fault wrong-execstart "the unit starts a binary name that is not installed" \
    edit "$R/telematics-gw/files/telematics-gw.service" 's#^ExecStart=/usr/bin/telematics-gw$#ExecStart=/usr/bin/telematics-gateway#'
fault gnssd-bad-mode "the config selects fix mode 0, which does not exist" \
    edit "$R/gnssd/files/gnssd.conf" 's/^mode=1$/mode=0/'
fault data-wrong-device "the mount unit waits for a device the board does not have" \
    edit "$R/data-mount/files/data.mount" -e 's#^What=tmpfs$#What=/dev/vdb1#' -e 's#^Type=tmpfs$#Type=ext4#' -e '/^Options=size=16m$/d'
fault logshipper-oom "the upload buffer is larger than the board's memory" \
    edit "$R/logshipper/files/logshipper.conf" 's/^buffer_mb=32$/buffer_mb=2048/'
echo "setup: $LAYER ready; branches:"
git branch --list | sed 's/^/  /'

if [ "${EDA_SKIP_POKY:-0}" != 1 ]; then
    cd "$YOCTO"
    # shellcheck disable=SC1091
    source poky/oe-init-build-env "$BUILD_DIR" >/dev/null
    grep -q "$LAYER" conf/bblayers.conf || bitbake-layers add-layer "$LAYER"
    grep -q '^QB_MEM' conf/local.conf || echo 'QB_MEM = "-m 512"' >> conf/local.conf
    echo "setup: layer added to $BUILD_DIR; QEMU memory set to 512 MB"
fi
