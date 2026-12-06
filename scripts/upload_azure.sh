#!/bin/bash
# Upload champions meta output to Azure Blob Storage
# Usage: AZURE_CHAMPIONS_SAS_TOKEN="sv=..." ./upload_azure.sh [output_dir]

set -euo pipefail

STORAGE_ACCOUNT="androidpokedex"
CONTAINER="champions-meta"
SAS_TOKEN="${AZURE_CHAMPIONS_SAS_TOKEN:-}"
OUTPUT_DIR="${1:-$(dirname "$0")/../output}"

if [ -z "$SAS_TOKEN" ]; then
  echo "❌ Error: AZURE_CHAMPIONS_SAS_TOKEN not set"
  exit 1
fi

if [ ! -d "$OUTPUT_DIR" ]; then
  echo "❌ Error: Output directory not found: $OUTPUT_DIR"
  exit 1
fi

BASE_URL="https://${STORAGE_ACCOUNT}.blob.core.windows.net/${CONTAINER}"
FAILED=0
PREVIOUS_DOUBLES=$(mktemp)
trap 'rm -f "$PREVIOUS_DOUBLES"' EXIT

# Apps can request an individual Pokémon without first loading the overview.
# Mirror Pages' removal of retired Doubles entries using the public overview
# as the manifest; only touch generated numeric paths it previously listed.
previous_status=$(curl -sS --connect-timeout 10 --max-time 30 --retry 2 \
  -o "$PREVIOUS_DOUBLES" -w "%{http_code}" -H "Cache-Control: no-cache" \
  "${BASE_URL}/battle_meta.json")
case "$previous_status" in
  200)
    stale_doubles=$(python3 - "$PREVIOUS_DOUBLES" "${OUTPUT_DIR}/battle_meta.json" <<'PY'
import json
import sys

def ids(path):
    with open(path) as data:
        result = [entry["dex_id"] for entry in json.load(data)["pokemon_usage"]]
    if not result or any(type(value) is not int or value < 1 for value in result):
        raise ValueError(f"Invalid Doubles dex IDs in {path}")
    return set(result)

print(*sorted(ids(sys.argv[1]) - ids(sys.argv[2])), sep="\n")
PY
    )
    ;;
  404) stale_doubles="" ;;
  *) echo "Azure Doubles overview check failed (HTTP ${previous_status})"; exit 1 ;;
esac

upload_blob() {
  local src="$1"
  local dest="$2"

  local status
  status=$(curl -s -o /dev/null -w "%{http_code}" -X PUT \
    -H "x-ms-blob-type: BlockBlob" \
    -H "Content-Type: application/json" \
    -H "Cache-Control: no-cache" \
    --data-binary "@${src}" \
    "${BASE_URL}/${dest}?${SAS_TOKEN}")

  if [ "$status" -ge 200 ] && [ "$status" -lt 300 ]; then
    return 0
  else
    echo "  ⚠️ Failed to upload ${dest} (HTTP ${status})"
    FAILED=$((FAILED + 1))
    return 1
  fi
}

echo "📤 Uploading to Azure Blob Storage..."

# Upload per-pokemon files
COUNT=0
for f in "${OUTPUT_DIR}"/pokemon/*.json; do
  [ -f "$f" ] || continue
  filename=$(basename "$f")
  upload_blob "$f" "pokemon/${filename}" && COUNT=$((COUNT + 1))
done

echo "  ✓ ${COUNT} pokemon files"

if [ "$FAILED" -eq 0 ]; then
  retired=0
  while IFS= read -r dex_id; do
    [ -n "$dex_id" ] || continue
    dest="pokemon/${dex_id}.json"
    status=$(curl -sS --connect-timeout 10 --max-time 30 --retry 2 \
      -o /dev/null -w "%{http_code}" -X DELETE "${BASE_URL}/${dest}?${SAS_TOKEN}")
    case "$status" in
      202|404) retired=$((retired + 1)) ;;
      403)
        echo "::warning::Azure credentials cannot remove old Doubles detail files (HTTP 403)."
        break
        ;;
      *) echo "Failed to remove ${dest} (HTTP ${status})"; FAILED=$((FAILED + 1)) ;;
    esac
  done <<< "$stale_doubles"
  echo "  ✓ ${retired} retired Doubles detail files removed or already absent"
fi

# Publish the new overview after its detail files have been uploaded.
if [ "$FAILED" -eq 0 ] && upload_blob "${OUTPUT_DIR}/battle_meta.json" "battle_meta.json"; then
  echo "  ✓ battle_meta.json"
fi

# Upload additive singles files under a separate namespace. Existing doubles
# blob destinations above are deliberately unchanged for app compatibility.
SINGLES_COUNT=0
if [ -f "${OUTPUT_DIR}/singles/battle_meta.json" ]; then
  if upload_blob "${OUTPUT_DIR}/singles/battle_meta.json" "singles/battle_meta.json"; then
    echo "  ✓ singles/battle_meta.json"
  fi

  for f in "${OUTPUT_DIR}"/singles/pokemon/*.json; do
    [ -f "$f" ] || continue
    filename=$(basename "$f")
    upload_blob "$f" "singles/pokemon/${filename}" && SINGLES_COUNT=$((SINGLES_COUNT + 1))
  done
  echo "  ✓ ${SINGLES_COUNT} singles pokemon files"
else
  echo "  ⚠️ singles/battle_meta.json not found, skipping singles upload"
fi

if [ "$FAILED" -gt 0 ]; then
  echo "⚠️ ${FAILED} upload(s) failed"
  exit 1
else
  echo "✅ Azure upload complete"
fi
