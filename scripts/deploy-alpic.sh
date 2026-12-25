#!/usr/bin/env bash
set -euo pipefail

root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
deployment_host=14ers-mcp-openai-app-0ed13284.alpic.live
environment_name="MCP Apps Preview"
production=false
if [[ ${1:-} == --production ]]; then
    production=true
    deployment_host=14ers.alpic.live
    environment_name=Production
    shift
fi
if [[ "$production" == true && $# == 0 ]]; then
    main_sha=$(git -C "$root" ls-remote --exit-code origin refs/heads/main | cut -f1)
    if [[ $(git -C "$root" rev-parse HEAD) != "$main_sha" ]]; then
        printf 'Production requires the commit currently on origin/main.\n' >&2
        exit 1
    fi
fi
cli=(npx --yes alpic@1.198.7)
if command -v alpic >/dev/null; then
    cli=(alpic)
fi

if [[ ${1:-} == --stage && $# == 2 ]]; then
    mkdir -p "$2"
    payload=$(cd "$2" && pwd)
    if [[ -n $(ls -A "$payload") ]]; then
        printf 'The staging directory must be empty.\n' >&2
        exit 1
    fi
    stage_only=true
elif [[ $# == 0 ]]; then
    project_id=${ALPIC_PROJECT_ID:-}
    if [[ -z "$project_id" ]]; then
        printf 'Set ALPIC_PROJECT_ID in your local deployment environment.\n' >&2
        exit 1
    fi
    if ! identity=$("${cli[@]}" whoami 2>&1) || [[ "$identity" == *"Not logged in"* ]]; then
        printf 'Alpic CLI authentication required. Run alpic login or configure ALPIC_API_KEY.\n' >&2
        exit 1
    fi
    environment_id=$(
        "${cli[@]}" environment inspect --non-interactive --project-id "$project_id" \
            --environment-name "$environment_name" --json |
        python3 -c '
import json
import sys
from urllib.parse import urlsplit

target = json.load(sys.stdin)
project, name, hostname = sys.argv[1:]
if (
    target.get("projectId") != project
    or target.get("name") != name
    or urlsplit(target.get("mcpServerUrl") or "").hostname != hostname
    or (name == "Production" and target.get("sourceBranch") != "main")
):
    sys.exit("The Alpic project, branch, or environment does not match the release target.")
print(target["id"])
' "$project_id" "$environment_name" "$deployment_host"
    )
    staging_root=$(mktemp -d)
    trap 'rm -rf -- "$staging_root"' EXIT
    payload="$staging_root/source"
    mkdir -m 755 "$payload"
    stage_only=false
else
    printf 'Usage: %s [--production] [--stage EMPTY_DIRECTORY]\n' "$0" >&2
    exit 2
fi

if ! git -C "$root" diff --quiet HEAD --; then
    printf 'Commit the tracked changes before staging a deployment.\n' >&2
    exit 1
fi

# The payload contains tracked source and generated public assets only. Make
# it readable after Alpic extracts it under its separate runtime account.
umask 022
chmod a+rx "$payload"
git -C "$root" archive HEAD | tar -xf - -C "$payload"
# Generated widget files are ignored in the Git checkout but needed by Alpic's
# upload. Keep the remaining rules, including the exclusions for secrets.
sed '/^assets\/\*\.js$/d; /^assets\/\*\.css$/d' "$payload/.gitignore" > "$payload/.gitignore.tmp"
mv "$payload/.gitignore.tmp" "$payload/.gitignore"
(
    cd "$root"
    env -u ALPIC_API_KEY ALPIC_HOST="$deployment_host" WIDGET_OUTPUT_DIR="$payload/assets" \
        node node_modules/tsx/dist/cli.mjs build-all.mts --alpic
)

if [[ "$stage_only" == true ]]; then
    printf 'Alpic payload for %s prepared at %s\n' "$deployment_host" "$payload"
    exit 0
fi

cd "$payload"
"${cli[@]}" deploy --non-interactive --runtime python3.13 \
    --project-id "$project_id" \
    --environment-id "$environment_id"
