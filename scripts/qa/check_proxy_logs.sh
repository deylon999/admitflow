#!/usr/bin/env bash
# An isolated proxy with an unavailable upstream must keep request data private.
set -euo pipefail
image=${1:?pass the built frontend deployment image}
container=$(docker run --detach --rm --publish '127.0.0.1::8080' \
  --add-host backend:127.0.0.1 \
  "$image")
trap 'docker stop "$container" > /dev/null' EXIT
endpoint=$(docker port "$container" 8080/tcp)
ready=false
for attempt in {1..15}; do
  if curl --noproxy '*' --fail --silent --max-time 2 --output /dev/null "http://$endpoint/"; then
    ready=true
    break
  fi
  sleep 1
done
if ! $ready; then
  echo 'Isolated reverse proxy did not start.' >&2
  exit 1
fi
status=$(curl --noproxy '*' --silent --show-error --max-time 5 --output /dev/null --write-out '%{http_code}' \
  "http://$endpoint/api/v1/watches/synthetic-owner-path?probe=synthetic-query-marker")
if [[ $status != 502 ]]; then
  echo "Expected HTTP 502 from the unavailable upstream, received $status." >&2
  exit 1
fi
logs=$(docker logs "$container" 2>&1)
if [[ $logs != *' GET 502 '* ]]; then
  echo 'The anonymized proxy access record was missing.' >&2
  exit 1
fi
if [[ $logs == *synthetic-owner-path* || $logs == *synthetic-query-marker* ]]; then
  echo 'Reverse proxy request diagnostics contain a private path or query.' >&2
  exit 1
fi
echo '502 is logged without its path or query.'
