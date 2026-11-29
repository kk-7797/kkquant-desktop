#!/usr/bin/env bash
# ============================================================================
#  KK Quant - one command build + publish to Gitee (macOS / Linux)
#
#  Usage:
#    ./scripts/release.sh 1.0.45
#    ./scripts/release.sh 1.0.45 --skip-tests
#    ./scripts/release.sh 1.0.45 --skip-build
#    ./scripts/release.sh 1.0.45 --no-push
#    ./scripts/release.sh 1.0.45 --dry-run
#
#  Windows users: use scripts\release.bat instead (it also drives the
#  pre-warmed build copy F:\kkbuild, which this script does not touch).
#
#  Token: $GITEE_TOKEN, or the gitee.com entry in ~/.git-credentials.
#  Kept compatible with bash 3.2 (macOS default): no associative arrays.
# ============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OWNER="${GITEE_OWNER:-qink3636}"
REPO="${GITEE_REPO:-kkquant-desktop}"

VERSION=""
SKIP_TESTS=0
SKIP_BUILD=0
NO_PUSH=0
DRY_RUN=0

for arg in "$@"; do
  case "$arg" in
    --skip-tests) SKIP_TESTS=1 ;;
    --skip-build) SKIP_BUILD=1 ;;
    --no-push)    NO_PUSH=1 ;;
    --dry-run)    DRY_RUN=1 ;;
    -h|--help)
      sed -n '3,15p' "$0"; exit 0 ;;
    -*)
      echo "unknown option: $arg" >&2; exit 2 ;;
    *)
      if [ -z "$VERSION" ]; then VERSION="$arg"; else
        echo "unexpected argument: $arg" >&2; exit 2
      fi ;;
  esac
done

step() { printf '\n== %s\n' "$*"; }
ok()   { printf '   %s\n' "$*"; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[ -n "$VERSION" ] || die "usage: release.sh <version> [--skip-tests] [--skip-build] [--no-push] [--dry-run]"
printf '%s' "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "bad version '$VERSION' (expected like 1.0.45)"
TAG="v$VERSION"
BRANCH="$(git -C "$ROOT" symbolic-ref --short HEAD)"

step "release $TAG"
ok "repo    : $ROOT"
ok "branch  : $BRANCH"
ok "skip tests: $SKIP_TESTS  skip build: $SKIP_BUILD  no push: $NO_PUSH"

step "0/8 preflight"
cd "$ROOT"
[ -z "$(git status --porcelain)" ] || die "working tree is not clean, commit or stash first"
ok "working tree clean"
if [ "$DRY_RUN" -eq 1 ]; then
  ok "dry-run: would bump to $VERSION, build, tag $TAG and publish"
  exit 0
fi

step "1/8 bump version -> $VERSION"
python3 - "$VERSION" <<'PY'
import io, re, sys
ver = sys.argv[1]
for path in ('package.json', 'src-tauri/tauri.conf.json'):
    t = io.open(path, encoding='utf-8').read()
    t, n = re.subn(r'("version"\s*:\s*")[^"]+(")',
                   lambda m: m.group(1) + ver + m.group(2), t, count=1)
    if not n:
        sys.exit('no version field in ' + path)
    io.open(path, 'w', encoding='utf-8', newline='').write(t)

p = 'src-tauri/Cargo.toml'
t = io.open(p, encoding='utf-8').read()
t, n = re.subn(r'(?m)^version\s*=\s*"[^"]+"', 'version = "%s"' % ver, t, count=1)
if not n:
    sys.exit('no version line in ' + p)
io.open(p, 'w', encoding='utf-8', newline='').write(t)

p = 'src-tauri/Cargo.lock'
t = io.open(p, encoding='utf-8').read()
i = t.find('name = "k-desktop-unified"')
if i < 0:
    sys.exit('Cargo.lock: package k-desktop-unified not found')
head, tail = t[:i], t[i:]
tail, n = re.subn(r'(?m)^version = "[^"]+"', 'version = "%s"' % ver, tail, count=1)
if not n:
    sys.exit('Cargo.lock: no version after the package anchor')
io.open(p, 'w', encoding='utf-8', newline='').write(head + tail)
PY
ok "package.json / tauri.conf.json / Cargo.toml / Cargo.lock updated"

step "2/8 quality gates"
if [ "$SKIP_TESTS" -eq 1 ]; then
  ok "skipped by --skip-tests"
else
  if [ -x "quant-desk/.venv/bin/python" ]; then
    ( cd quant-desk && .venv/bin/python -m pytest -q )
  elif [ -x "quant-desk/.venv/Scripts/python.exe" ]; then
    ( cd quant-desk && .venv/Scripts/python.exe -m pytest -q )
  else
    ok "no quant-desk venv, pytest skipped"
  fi
  npm run type-check
  npx vitest run
fi

step "3/8 build"
if [ "$SKIP_BUILD" -eq 1 ]; then
  ok "skipped by --skip-build"
else
  npm run build
  npx tauri build
fi

step "4/8 collect bundles"
BUNDLE="src-tauri/target/release/bundle"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
: > "$TMP/assets.txt"
find "$BUNDLE" -type f \( -name '*.msi' -o -name '*.exe' -o -name '*.dmg' \
  -o -name '*.deb' -o -name '*.AppImage' \) 2>/dev/null | sort > "$TMP/assets.txt"
[ -s "$TMP/assets.txt" ] || die "no installer found under $BUNDLE"
: > "$TMP/map.tsv"
while IFS= read -r f; do
  case "$f" in
    *.msi)      name="KKQuant_${VERSION}_x64_zh-CN.msi" ;;
    *.exe)      name="KKQuant_${VERSION}_x64-setup.exe" ;;
    *.dmg)      name="KKQuant_${VERSION}_${ARCH:-arm64}.dmg" ;;
    *.deb)      name="KKQuant_${VERSION}_amd64.deb" ;;
    *.AppImage) name="KKQuant_${VERSION}_x86_64.AppImage" ;;
    *)          name="KKQuant_${VERSION}_asset" ;;
  esac
  printf '%s\t%s\n' "$name" "$f" >> "$TMP/map.tsv"
  ok "$f ($(wc -c <"$f" | tr -d ' ') bytes)"
done < "$TMP/assets.txt"

step "5/8 commit + tag"
git add -A
if [ -n "$(git diff --cached --name-only)" ]; then
  git commit -m "chore(release): $TAG" >/dev/null
  ok "committed: chore(release): $TAG"
else
  ok "nothing to commit"
fi
TAG_IS_NEW=1
if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then
  ok "tag $TAG already exists, kept as is"
  TAG_IS_NEW=0
else
  git tag -a "$TAG" -m "KK Quant $TAG"
  ok "tagged $TAG"
fi
if [ "$NO_PUSH" -eq 1 ]; then
  ok "git push skipped by --no-push"
  step "done (local only)"
  exit 0
fi
git push origin "$BRANCH"
if [ "$TAG_IS_NEW" -eq 1 ]; then
  git push origin "$TAG"
fi
ok "pushed $BRANCH + tag"

step "6/8 Gitee release"
TOKEN="${GITEE_TOKEN:-}"
if [ -z "$TOKEN" ] && [ -f "$HOME/.git-credentials" ]; then
  TOKEN="$(grep -m1 'gitee.com' "$HOME/.git-credentials" \
    | sed -E 's#https://[^:]+:([^@]+)@.*#\1#')"
fi
[ -n "$TOKEN" ] || die "no Gitee token: export GITEE_TOKEN or save gitee.com credentials"
API="https://gitee.com/api/v5/repos/$OWNER/$REPO"
AUTH="Authorization: token $TOKEN"

curl -sS "$API/releases?per_page=100" -H "$AUTH" -o "$TMP/releases.json"
REL_ID="$(TAG="$TAG" python3 -c '
import json, os, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
print(next((str(r["id"]) for r in d if r.get("tag_name") == os.environ["TAG"]), ""))' "$TMP/releases.json")"

if [ -z "$REL_ID" ]; then
  python3 - "$TMP/body.json" "$TAG" "$VERSION" "docs/release-notes/$TAG.md" "$ROOT" <<'PY'
import io, json, subprocess, sys, datetime
out, tag, ver, notes, root = sys.argv[1:6]
try:
    body = io.open(notes, encoding='utf-8').read()
except IOError:
    log = subprocess.check_output(
        ['git', 'log', '--pretty=- %s', '-n', '15'], cwd=root).decode('utf-8')
    body = ("- built %s\n\n### Changes\n%s\n\n"
            "> Auto-update service is not deployed; download the installer manually."
            % (datetime.date.today().isoformat(), log))
json.dump({"tag_name": tag, "name": "KK Quant %s" % tag,
           "body": body, "target_commitish": "master"},
          io.open(out, 'w', encoding='utf-8'), ensure_ascii=False)
PY
  REL_ID="$(curl -sS -X POST "$API/releases" -H "$AUTH" \
    -H 'Content-Type: application/json; charset=utf-8' \
    --data-binary @"$TMP/body.json" \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
  ok "release created (#$REL_ID)"
else
  ok "release exists (#$REL_ID), assets will be appended"
fi

step "7/8 upload assets"
while IFS="	" read -r name f; do
  code="$(curl -sS -o "$TMP/up.log" -w '%{http_code}' -X POST \
    "$API/releases/$REL_ID/attach_files?access_token=$TOKEN" \
    -F "file=@$f;filename=$name")"
  [ "$code" = "201" ] || die "upload $name failed (HTTP $code: $(cat "$TMP/up.log"))"
  ok "uploaded $name"
done < "$TMP/map.tsv"

step "8/8 verify downloads"
curl -sS "$API/releases/$REL_ID" -H "$AUTH" -o "$TMP/rel.json"
python3 - "$TMP/rel.json" "$TMP/map.tsv" <<'PY'
import json, os, sys, urllib.request
rel = json.load(open(sys.argv[1], encoding='utf-8'))
want = {}
for line in open(sys.argv[2], encoding='utf-8'):
    name, path = line.rstrip('\n').split('\t', 1)
    want[name] = os.path.getsize(path)
checked = 0
for a in rel.get('assets', []):
    if a['name'] not in want:
        continue
    req = urllib.request.Request(a['browser_download_url'], method='HEAD')
    size = urllib.request.urlopen(req, timeout=30).headers.get('Content-Length')
    if int(size) != want[a['name']]:
        sys.exit('asset %s size mismatch: remote %s / local %s'
                 % (a['name'], size, want[a['name']]))
    print('   %s OK (%s bytes)' % (a['name'], size))
    checked += 1
if checked < len(want):
    print('   warning: only %d/%d assets verified' % (checked, len(want)))
PY

printf '\ndone: https://gitee.com/%s/%s/releases/tag/%s\n' "$OWNER" "$REPO" "$TAG"
