#!/usr/bin/env bash
# Build the studio images for one version: aimantra-api (also the worker), aimantra-web, aimantra-renderer.
source "$(dirname "$0")/lib.sh"
VERSION="${1:?usage: images.sh x.y.z}"
cd "$ROOT"
for img in api web renderer; do
  say "building aimantra-$img:$VERSION"
  docker build --platform linux/arm64 -f "infra/$img.Dockerfile" -t "aimantra-$img:$VERSION" \
    --label "org.opencontainers.image.version=$VERSION" \
    --label "org.opencontainers.image.revision=$(git rev-parse HEAD)" .
done
