#!/bin/sh
# Bygger resources.rcc med Qt6 rcc i en Debian-container. Resultatet hamnar i ut/, som git inte följer.
# AppLoad-mappen på plattan blir då ut/ (manifest.json, icon.png om den finns, resources.rcc).
set -e
cd "$(dirname "$0")"
mkdir -p ut
cp manifest.json icon.png ut/
MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W 2>/dev/null || pwd):/app" -w /app debian:trixie-slim sh -c \
  'apt-get update -qq >/dev/null && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends qt6-base-dev-tools >/dev/null && /usr/lib/qt6/libexec/rcc --binary -o ut/resources.rcc application.qrc'
echo "Klar: $(pwd)/ut"
