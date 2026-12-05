#!/usr/bin/env bash
# Build the Lambda package contents into backend/build/ (Terraform zips it).
# Targets the Lambda runtime (Linux arm64, Python 3.13) regardless of where this runs.
# boto3 is left out: the Lambda runtime already provides it.
set -euo pipefail
cd "$(dirname "$0")"

rm -rf build
mkdir build
grep -v -i '^boto3' requirements.txt > build/.requirements-lambda.txt
pip install --quiet --no-compile --target build \
  --platform manylinux2014_aarch64 --python-version 3.13 --implementation cp --only-binary=:all: \
  -r build/.requirements-lambda.txt
rm build/.requirements-lambda.txt
cp -r app build/app
find build -name '__pycache__' -type d -prune -exec rm -rf {} +
echo "Built $(du -sh build | cut -f1) in backend/build"
