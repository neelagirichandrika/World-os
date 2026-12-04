#!/usr/bin/env bash
# Creates and locks down the private asset bucket described in README.md.
#
# NOT RUN: this repository was developed without an AWS account, so this script has never been
# executed. Read it, then run it yourself with credentials from your own SSO profile or role (never
# static keys in the repo). It prints the plan and changes nothing unless you pass --yes.
#
#   BUCKET=my-worldos-assets WEB_ORIGIN=https://app.example.com AWS_REGION=eu-west-1 \
#     ./provision-bucket.sh [--yes]
set -euo pipefail

: "${BUCKET:?set BUCKET to the bucket name}"
: "${WEB_ORIGIN:?set WEB_ORIGIN to the exact https origin of the web app (no wildcard)}"
: "${AWS_REGION:?set AWS_REGION}"
case "$WEB_ORIGIN" in
  https://*) ;;
  *) echo "WEB_ORIGIN must start with https://" >&2; exit 2 ;;
esac
case "$WEB_ORIGIN" in
  *"*"*) echo "wildcard origins are not allowed" >&2; exit 2 ;;
esac

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

sed "s|<BUCKET_NAME>|${BUCKET}|g" "$here/s3-bucket-policy.json" > "$tmp/policy.json"
sed "s|<WEB_ORIGIN[^\"]*>|${WEB_ORIGIN}|" "$here/s3-cors.json" > "$tmp/cors.json"

cat <<PLAN
Plan for bucket ${BUCKET} in ${AWS_REGION}:
  1. create the bucket (private, bucket-owner-enforced ownership)
  2. block all public access
  3. default encryption SSE-S3
  4. deny non-TLS requests (s3-bucket-policy.json)
  5. CORS for ${WEB_ORIGIN} only (s3-cors.json)
  6. expire quarantine/ after 1 day (s3-lifecycle.json)
It does not create IAM roles; attach the policies in this directory to your task roles yourself.
PLAN

if [ "${1:-}" != "--yes" ]; then
  echo "Dry run only. Re-run with --yes to apply."
  exit 0
fi

location=()
if [ "$AWS_REGION" != "us-east-1" ]; then
  location=(--create-bucket-configuration "LocationConstraint=${AWS_REGION}")
fi

aws s3api create-bucket --bucket "$BUCKET" --region "$AWS_REGION" \
  --object-ownership BucketOwnerEnforced "${location[@]}"
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$BUCKET" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-bucket-policy --bucket "$BUCKET" --policy "file://$tmp/policy.json"
aws s3api put-bucket-cors --bucket "$BUCKET" --cors-configuration "file://$tmp/cors.json"
aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" \
  --lifecycle-configuration "file://$here/s3-lifecycle.json"
echo "done: ${BUCKET}"
