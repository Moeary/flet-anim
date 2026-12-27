#!/usr/bin/env bash
# Read a distributor-approved archive only on trusted CI runs. The URL can be signed.
set -euo pipefail
if [[ "$SDK_URL" != https://* || ! "$SDK_SHA256" =~ ^[0-9a-f]{64}$ ]]; then
    echo "::error::Set CUBISM_SDK_URL and CUBISM_SDK_SHA256 for the approved SDK archive"
    exit 1
fi
cd "$RUNNER_TEMP"
curl -q --proto '=https' --fail --silent --location --retry 2 --max-time 240 \
    --output cubism.zip --url "$SDK_URL"
python - <<'PY'
import hashlib
import os
from pathlib import Path

sdk = Path("cubism.zip").resolve()
with sdk.open("rb") as stream:
    if hashlib.file_digest(stream, "sha256").hexdigest() != os.environ["SDK_SHA256"]:
        raise SystemExit("::error::Unexpected Cubism SDK digest")
with open(os.environ["GITHUB_ENV"], "a", encoding="utf8") as env:
    print(f"CUBISM_SDK={sdk}", file=env)
PY
