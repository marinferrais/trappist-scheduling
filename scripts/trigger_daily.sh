#!/usr/bin/env bash
# Start the "Daily schedule update" workflow now (Google Sheet + website).
#
# GitHub's own schedule in daily.yml is best effort and has started up to 21 h
# late, so a cron job on a local machine runs this every morning; the GitHub
# schedule stays as a backup. Setup: README.md, section "Run time".
#
# Needs a fine-grained GitHub token limited to this repository with
# "Actions: Read and write", in $TRAPSCHED_TOKEN or in the file
# ~/.config/trapsched/github-token (readable only by you).

set -euo pipefail

repo="${TRAPSCHED_REPO:-marinferrais/trappist-scheduling}"
token_file="${TRAPSCHED_TOKEN_FILE:-$HOME/.config/trapsched/github-token}"
now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

token="${TRAPSCHED_TOKEN:-}"
if [ -z "$token" ]; then
    if [ ! -e "$token_file" ]; then
        echo "$(now) no token: set TRAPSCHED_TOKEN or create $token_file" >&2
        exit 2
    fi
    if [ ! -r "$token_file" ]; then
        echo "$(now) cannot read $token_file: run  chmod 600 $token_file" >&2
        exit 2
    fi
    token="$(tr -d '[:space:]' < "$token_file")"
fi

body="$(mktemp)"
trap 'rm -f "$body"' EXIT

# The token is passed through a file descriptor, not on the command line,
# so other users of the machine cannot see it in `ps`.
code="$(curl -sS --retry 3 --retry-connrefused --max-time 30 \
    -o "$body" -w '%{http_code}' -X POST \
    -H @<(printf 'Authorization: Bearer %s\n' "$token") \
    -H "Accept: application/vnd.github+json" \
    -H "X-GitHub-Api-Version: 2022-11-28" \
    -d '{"ref": "main", "inputs": {"dry_run": "false"}}' \
    "https://api.github.com/repos/$repo/actions/workflows/daily.yml/dispatches")" \
    || code="no answer"

case "$code" in
    200|204)
        echo "$(now) daily update started: https://github.com/$repo/actions/workflows/daily.yml"
        ;;
    *)
        echo "$(now) could not start the daily update (HTTP $code): $(head -c 300 "$body")" >&2
        exit 1
        ;;
esac
