#!/usr/bin/env bash
set -euo pipefail
[[ "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
base=$(sed -n 's/^ARG PYTHON_IMAGE=//p' Dockerfile)
[[ "$base" =~ ^python:3\.12-slim@sha256:[a-f0-9]{64}$ ]]
for role in studio projects; do
  file=Dockerfile
  if [[ "$role" == projects ]]; then file=Dockerfile.projects; fi
  layout="$RUNNER_TEMP/$role-oci"
  docker buildx build --platform linux/amd64 --tag "studio-$role:$GITHUB_SHA" --file "$file" \
    --build-arg "STUDIO_BUILD=$GITHUB_SHA" --build-arg "PYTHON_IMAGE=$base" \
    --sbom=true --provenance=mode=max --output "type=oci,tar=false,dest=$layout" .
  python -B tools/image_evidence.py "$layout" "$RUNNER_TEMP/evidence" "$role" "$GITHUB_SHA" "$base"
  tag=$(jq -r .tag "$RUNNER_TEMP/evidence/$role.json")
  skopeo copy --override-os linux --override-arch amd64 "oci:$layout" "docker-daemon:$tag"
  test "$(docker image inspect "$tag" -f '{{.Id}}')" = "$(jq -r .config "$RUNNER_TEMP/evidence/$role.json")"
done
