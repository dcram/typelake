#!/bin/sh
# Creates the bucket and registers it in the catalog. Safe to run again.
set -eu

echo "Creating bucket '$WAREHOUSE'"
code=$(curl -s -o /tmp/out -w '%{http_code}' -X PUT \
  --aws-sigv4 "aws:amz:$S3_REGION:s3" --user "$S3_ACCESS_KEY:$S3_SECRET_KEY" \
  "$S3_ENDPOINT/$WAREHOUSE")
case "$code" in 200|409) ;; *) cat /tmp/out; echo "HTTP $code"; exit 1 ;; esac

if ! curl -sf "$CATALOG_URL/management/v1/info" | grep -q '"bootstrapped":true'; then
  echo "Bootstrapping the catalog"
  curl -sS --fail-with-body -X POST "$CATALOG_URL/management/v1/bootstrap" \
    -H 'Content-Type: application/json' -d '{"accept-terms-of-use": true}'
fi

if curl -sf "$CATALOG_URL/management/v1/warehouse" | grep -q "\"name\":\"$WAREHOUSE\""; then
  echo "Warehouse '$WAREHOUSE' already registered"
  exit 0
fi

echo "Registering warehouse '$WAREHOUSE'"
curl -sS --fail-with-body -X POST "$CATALOG_URL/management/v1/warehouse" \
  -H 'Content-Type: application/json' -d @- <<JSON
{
  "warehouse-name": "$WAREHOUSE",
  "storage-profile": {
    "type": "s3",
    "bucket": "$WAREHOUSE",
    "endpoint": "$S3_ENDPOINT",
    "region": "$S3_REGION",
    "path-style-access": true,
    "flavor": "s3-compat",
    "sts-enabled": false
  },
  "storage-credential": {
    "type": "s3",
    "credential-type": "access-key",
    "access-key-id": "$S3_ACCESS_KEY",
    "secret-access-key": "$S3_SECRET_KEY"
  }
}
JSON
