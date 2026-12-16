#!/bin/sh
set -eu
if [ "${1-}" = catalog ]; then
    shift
    exec python3 -B "$(dirname "$0")/install.py" credentials catalog "$@"
fi
exec python3 -IB "$(dirname "$0")/credentials.py" "$@"
