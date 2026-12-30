#!/bin/sh
# Runs the README's Getting started commands from a wheel, in an empty folder.
set -eux
wheel=$(realpath "$1")
cd "$(mktemp -d)"
uvx --python 3.15 --from "$wheel" typelake init demo
cd demo
uv run typelake up
uv run typelake run
uv run typelake show DailyRevenue | tee shown.txt
grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2} +[0-9.]+ +[0-9]+$' shown.txt
uv run typelake plan > /dev/null
uv run typelake run --var since=1998-01-01
uv run typelake down
