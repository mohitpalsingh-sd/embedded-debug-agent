#!/usr/bin/env bash
# Build the lab image from whatever branch the layer is on.
set -eo pipefail
. "$(dirname "$0")/env.sh"
yocto_env
bitbake "$IMAGE"
