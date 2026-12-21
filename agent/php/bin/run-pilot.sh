#!/bin/sh
set -eu
umask 077
LC_ALL=C
export LC_ALL

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
exec /bin/sh "$script_dir/run-cron.sh" --publish=1 "$@"
