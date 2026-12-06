#!/usr/bin/env bash
# Makes the self-made certificate that signs the macOS app. Run once:
#   bash packaging/make_signing_cert.sh
#
# Why: macOS remembers privacy permissions (Full Disk Access, folder access) per
# app identity. An unsigned (ad-hoc) build gets a new identity every time it's
# rebuilt, so every update would ask for permissions again. Signed with the same
# certificate, every build keeps one identity and keeps its permissions.
#
# Writes ~/.diskmosaic-signing/DiskMosaic-signing.p12 and its password (keep a
# backup: a new certificate means granting permissions once more), and stores
# both as GitHub Actions secrets so CI signs with the same identity.
# It's self-made, not an Apple Developer ID, so Gatekeeper still shows
# "Open Anyway" the first time on other people's Macs.
set -euo pipefail
DIR="$HOME/.diskmosaic-signing"
P12="$DIR/DiskMosaic-signing.p12"
PWFILE="$DIR/password"
[ -e "$P12" ] && { echo "$P12 already exists; not replacing it."; exit 1; }
mkdir -p "$DIR" && chmod 700 "$DIR"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/cert.cnf" <<'EOF'
[req]
distinguished_name = dn
x509_extensions = ext
prompt = no
[dn]
CN = DiskMosaic Self-Signed
[ext]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,codeSigning
EOF
# /usr/bin/openssl (LibreSSL) writes a .p12 that macOS's `security import` reads.
/usr/bin/openssl req -new -x509 -newkey rsa:2048 -nodes -days 7300 \
  -keyout "$TMP/key.pem" -out "$TMP/cert.pem" -config "$TMP/cert.cnf" 2>/dev/null
( umask 077; /usr/bin/openssl rand -hex 24 > "$PWFILE" )
/usr/bin/openssl pkcs12 -export -inkey "$TMP/key.pem" -in "$TMP/cert.pem" \
  -name "DiskMosaic Self-Signed" -out "$P12" -passout file:"$PWFILE"
chmod 600 "$P12"
echo "Made $P12"
/usr/bin/openssl x509 -in "$TMP/cert.pem" -noout -subject -enddate -fingerprint -sha1

if [ "${1:-}" != "--no-github" ]; then
  base64 -i "$P12" | gh secret set MACOS_SIGNING_P12
  gh secret set MACOS_SIGNING_PASSWORD < "$PWFILE"
  echo "Saved GitHub secrets MACOS_SIGNING_P12 and MACOS_SIGNING_PASSWORD."
fi
