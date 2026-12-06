#!/usr/bin/env bash
# Signs DiskMosaic.app with the self-made certificate from make_signing_cert.sh,
# so every build has the same identity and macOS keeps its permissions.
#   bash packaging/sign_mac.sh dist/DiskMosaic.app
# The certificate comes from MACOS_SIGNING_P12 (base64) and MACOS_SIGNING_PASSWORD
# (GitHub Actions secrets), or from ~/.diskmosaic-signing on your Mac. Without
# either it signs ad-hoc, which works but asks for permissions again after
# every update. Uses a throwaway keychain, so your own keychains aren't touched.
set -euo pipefail
APP="$1"
SIGN_DIR="$HOME/.diskmosaic-signing"
TMP="$(mktemp -d)"
KC="$TMP/signing.keychain-db"
OLD_KEYCHAINS=()
cleanup() {
  # Put the keychain search list back the way it was.
  [ "${#OLD_KEYCHAINS[@]}" -gt 0 ] && security list-keychains -d user -s "${OLD_KEYCHAINS[@]}" || true
  security delete-keychain "$KC" 2>/dev/null || true
  rm -rf "$TMP"
}
trap cleanup EXIT

if [ -n "${MACOS_SIGNING_P12:-}" ]; then
  echo "$MACOS_SIGNING_P12" | base64 --decode > "$TMP/cert.p12"
  P12_PASSWORD="$(printf %s "${MACOS_SIGNING_PASSWORD:?MACOS_SIGNING_PASSWORD is not set}" | tr -d '\r\n')"
elif [ -f "$SIGN_DIR/DiskMosaic-signing.p12" ]; then
  cp "$SIGN_DIR/DiskMosaic-signing.p12" "$TMP/cert.p12"
  P12_PASSWORD="$(cat "$SIGN_DIR/password")"
else
  echo "WARNING: no signing certificate (see packaging/make_signing_cert.sh); signing ad-hoc." >&2
  echo "         macOS will ask for permissions again after every update of this build." >&2
  codesign --force --deep --sign - "$APP"
  codesign --verify --deep --strict "$APP"
  exit 0
fi

KC_PASSWORD="$(/usr/bin/openssl rand -hex 16)"
echo "sign: making a temporary keychain"
security create-keychain -p "$KC_PASSWORD" "$KC"
security set-keychain-settings "$KC"            # no auto-lock during the build
security unlock-keychain -p "$KC_PASSWORD" "$KC"
echo "sign: importing the certificate"
security import "$TMP/cert.p12" -k "$KC" -P "$P12_PASSWORD" -T /usr/bin/codesign >/dev/null
security set-key-partition-list -S apple-tool:,apple: -s -k "$KC_PASSWORD" "$KC" >/dev/null 2>&1
# Older macOS (such as the CI runners) only finds signing identities in
# keychains on the search list, so add it there until cleanup() restores it.
while IFS= read -r k; do
  k="${k#"${k%%[![:space:]]*}"}"; k="${k#\"}"; k="${k%\"}"
  [ -n "$k" ] && OLD_KEYCHAINS+=("$k")
done < <(security list-keychains -d user)
security list-keychains -d user -s "$KC" "${OLD_KEYCHAINS[@]}"
IDENTITY="$(security find-identity -p codesigning "$KC" | awk '/DiskMosaic Self-Signed/{print $2; exit}')"
[ -n "$IDENTITY" ] || { echo "Signing certificate not found in the .p12" >&2; exit 1; }

echo "sign: signing with $IDENTITY"
codesign --force --deep --sign "$IDENTITY" --keychain "$KC" "$APP"
codesign --verify --deep --strict "$APP"
echo "Signed $APP:"
codesign -dr- "$APP" 2>&1 | grep designated
