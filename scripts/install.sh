#!/bin/sh
set -eu
version=${SIFT_VERSION:-v0.1.0}
dest=${SIFT_INSTALL_DIR:-"$HOME/.local/bin"}
case "$(uname -s)" in
  Darwin) os=macos ;;
  Linux) os=linux ;;
  *) echo "Unsupported OS. On Windows use install.ps1." >&2; exit 1 ;;
esac
case "$(uname -m)" in
  arm64|aarch64) arch=arm64 ;;
  x86_64|amd64) arch=x64 ;;
  *) echo "Unsupported architecture: $(uname -m)" >&2; exit 1 ;;
esac
asset=sift-$os-$arch
base=https://github.com/cicwak/sift/releases/download/$version
mkdir -p "$dest"
tmp=$(mktemp -d "$dest/.sift-install.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
curl -fsSL "$base/$asset" -o "$tmp/$asset"
curl -fsSL "$base/SHA256SUMS" -o "$tmp/SHA256SUMS"
expected=$(awk -v asset="$asset" '$2 == asset {print $1}' "$tmp/SHA256SUMS")
if command -v sha256sum >/dev/null 2>&1; then
  actual=$(sha256sum "$tmp/$asset" | awk '{print $1}')
else
  actual=$(shasum -a 256 "$tmp/$asset" | awk '{print $1}')
fi
if [ -z "$actual" ] || [ "$actual" != "$expected" ]; then
  echo "Checksum mismatch for $asset" >&2; exit 1
fi
chmod 755 "$tmp/$asset"
"$tmp/$asset" --version
mv -f "$tmp/$asset" "$dest/sift"
echo "Installed $dest/sift"
case ":$PATH:" in *":$dest:"*) ;; *) echo "Add $dest to your PATH." ;; esac
