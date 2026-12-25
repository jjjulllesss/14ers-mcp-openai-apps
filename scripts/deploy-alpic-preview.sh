#!/usr/bin/env bash
set -euo pipefail

root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
preview_host=14ers-mcp-openai-app-0ed13284.alpic.live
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
    if ! identity=$("${cli[@]}" whoami 2>&1) || [[ "$identity" == *"Not logged in"* ]]; then
        printf 'Alpic CLI authentication required. Run alpic login or configure ALPIC_API_KEY.\n' >&2
        exit 1
    fi
    staging_root=$(mktemp -d)
    trap 'rm -rf -- "$staging_root"' EXIT
    payload="$staging_root/source"
    mkdir -m 755 "$payload"
    stage_only=false
else
    printf 'Usage: %s [--stage EMPTY_DIRECTORY]\n' "$0" >&2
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
    env -u ALPIC_API_KEY ALPIC_HOST="$preview_host" WIDGET_OUTPUT_DIR="$payload/assets" \
        node node_modules/tsx/dist/cli.mjs build-all.mts --alpic
)

if [[ "$stage_only" == true ]]; then
    printf 'Alpic preview payload prepared at %s\n' "$payload"
    exit 0
fi

cd "$payload"
"${cli[@]}" deploy --non-interactive --runtime python3.13 \
    --project-id prj_5nvre3ky5gyv0kubfehu7 \
    --environment-id env_iq6estb76kd1bgxox5if1
