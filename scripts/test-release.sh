#!/bin/sh
# Run in the publisher's isolated test copy, using that release's wheel lock.
set -eu
cd "$(dirname "$0")/.."
venv=$(mktemp -d)
trap 'rm -rf -- "$venv"' EXIT
python3.13 -m venv "$venv"
"$venv/bin/python" -m pip install --only-binary=:all: --require-hashes -r deploy/catalog/requirements.txt
"$venv/bin/python" -m pip check
"$venv/bin/python" -B -m unittest discover -s tests -v
