#!/usr/bin/env bash
# Build the lab image for the Raspberry Pi 3B+ from whatever branch the layer is on.
set -eo pipefail
. "$(dirname "$0")/env.sh"
yocto_env
bitbake "$IMAGE"
