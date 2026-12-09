#!/usr/bin/env bash
# An isolated proxy with an unavailable upstream must keep request data private.
set -euo pipefail
image=${1:?pass the built frontend deployment image}
container=$(docker run --detach --rm --publish '127.0.0.1::8080' \
  --add-host backend:127.0.0.1 \
  "$image")
trap 'docker stop "$container" > /dev/null' EXIT
endpoint=$(docker port "$container" 8080/tcp)
status=$(curl --silent --show-error --retry 5 --retry-connrefused --retry-delay 1 \
  --output /dev/null --write-out '%{http_code}' \
  "http://$endpoint/api/v1/watches/synthetic-owner-path?probe=synthetic-query-marker")
[[ $status == 502 ]]
logs=$(docker logs "$container" 2>&1)
[[ $logs == *' GET 502 '* ]]
if [[ $logs == *synthetic-owner-path* || $logs == *synthetic-query-marker* ]]; then
  echo 'Reverse proxy request diagnostics contain a private path or query.' >&2
  exit 1
fi
echo '502 is logged without its path or query.'
