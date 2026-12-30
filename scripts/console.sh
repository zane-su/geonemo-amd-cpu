#!/usr/bin/env bash
# Optional unmodified upstream reference Console. No custom task pages.
name=node-v22.22.0-linux-x64
file="$BASE/downloads/$name.tar.xz"
if [[ ! -x "$BASE/node/bin/node" ]]; then
  if [[ ! -e "$file" ]]; then
    require_download "$file"
    curl -q --proto '=https' --proto-redir '=https' -fLsS --retry 5 --retry-all-errors -C - \
      -o "$file.part" "https://nodejs.org/dist/v22.22.0/$name.tar.xz"
    mv "$file.part" "$file"
  fi
  printf '%s  %s\n' 9aa8e9d2298ab68c600bd6fb86a6c13bce11a4eca1ba9b39d79fa021755d7c37 "$file" | sha256sum -c -
  mkdir -p "$BASE/node"
  tar -xJf "$file" --strip-components=1 -C "$BASE/node"
fi
export PATH="$BASE/node/bin:$PATH" npm_config_cache="$BASE/cache/npm"
if [[ -f "$BASE/current-ui/.amd-ready" ]]; then
  test "$(cat "$BASE/current-ui/.amd-ready")" = "$REV"
  echo 'Console is already built.'
  exit 0
fi
work="$(mktemp -d "$BASE/console-XXXXXXXX")"
cp -a "$SRC/reference/application/console/." "$work/"
cd "$work"
npm ci --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org/ --fetch-retries=3
node scripts/collect-attribution.mjs "$PWD" "$work-attribution"
NODE_ENV=production NEXT_PUBLIC_GEONEMO_SERVICES_GIT_SHA="$REV" npm run build -- --webpack
test -e .next/standalone/server.js
cp -a .next/static .next/standalone/.next/
cp -a public .next/standalone/
cp LICENSE NOTICE .next/standalone/
mv -T "$work-attribution" .next/standalone/third-party-notices
printf '%s\n' "$REV" >.next/standalone/.amd-ready
mv -T .next/standalone "$BASE/current-ui"
echo 'Official Console built. Enable with python3 geoctl.py start.'
