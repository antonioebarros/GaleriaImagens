#!/bin/sh
set -eu

python=${GALERIA_PYTHON:-python3}
if ! command -v "$python" >/dev/null 2>&1; then
    printf '%s\n' 'Instale o Python 3.10 ou mais recente pelo gerenciador da sua distribuição.' >&2
    exit 1
fi

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$python" -E -s -B "$project_dir/installer/linux.py" "$@"
