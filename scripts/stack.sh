#!/usr/bin/env bash
set -eu
if [[ -z ${RUNTIME:-} ]]; then
  if docker info >/dev/null 2>&1; then RUNTIME=docker; else RUNTIME=podman; fi
fi
compose=("$RUNTIME" compose --project-name "meter-import-$$")
cleanup() {
  status=$?
  if (( status )); then "${compose[@]}" logs --no-color --tail 60 >&2 || true; fi
  "${compose[@]}" down --volumes --rmi local
  exit "$status"
}
trap cleanup EXIT
"${compose[@]}" up --build -d --wait --wait-timeout 150
"${compose[@]}" exec -T worker python -m meter.cli setup
"${compose[@]}" exec -T worker "$@"
