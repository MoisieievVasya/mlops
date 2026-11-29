#!/usr/bin/env bash
# The image tag: the commit, 12 characters — `-dirty` appended when the tree has changes,
# so a tag never names a commit that does not describe the code inside the image.
set -euo pipefail
cd "$(dirname "$0")/.."
tag=$(git rev-parse --short=12 HEAD)
[[ -z "$(git status --porcelain)" ]] || tag="${tag}-dirty"
echo "$tag"
