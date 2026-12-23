#!/usr/bin/env bash
set -euo pipefail

# Build Unity Catalog OSS locally for isolated multi-engine verification.
TARGET_DIR="${1:-$HOME/opt/unitycatalog}"
UC_TAG="${UC_TAG:-v0.8.0}"

if [ -d "$TARGET_DIR/server" ]; then
  echo "Unity Catalog OSS already present at $TARGET_DIR"
  echo "Export UC_HOME=$TARGET_DIR and run: make all"
  exit 0
fi

mkdir -p "$(dirname "$TARGET_DIR")"
git clone --depth 1 --branch "$UC_TAG" https://github.com/unitycatalog/unitycatalog.git "$TARGET_DIR"
cd "$TARGET_DIR"
build/sbt package

echo "Built Unity Catalog OSS at $TARGET_DIR"
echo "Run: UC_HOME=$TARGET_DIR make all"
