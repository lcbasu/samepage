#!/usr/bin/env bash
# Run Meko locally for this repo without installing a login service or touching your agents' configs.
# Downloads the official release from github.com/yugabyte/meko, checks its SHA256, keeps data in .meko-data/.
set -euo pipefail
cd "$(dirname "$0")/.."
VER=${MEKO_VERSION:-1.20261215.0}
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) PLAT=darwin-arm64 ;; Linux-x86_64) PLAT=linux-x64 ;; Linux-aarch64) PLAT=linux-arm64 ;;
  *) echo "Meko supports Apple Silicon macOS and Linux x64/arm64"; exit 1 ;;
esac
mkdir -p .tools .meko-data
if [ ! -x ".tools/meko-$VER/bin/meko" ]; then
  (cd .tools && gh release download "meko-v$VER" -R yugabyte/meko -p "meko-$VER-$PLAT.tar.gz" -p SHA256SUMS --clobber \
    && shasum -a 256 -c SHA256SUMS --ignore-missing && tar xzf "meko-$VER-$PLAT.tar.gz" && rm "meko-$VER-$PLAT.tar.gz")
fi
[ -f .meko-data/config.toml ] || printf '[call_home]\nenabled = false\n' > .meko-data/config.toml
".tools/meko-$VER/bin/meko" start --data-dir "$PWD/.meko-data"
echo
echo "export MEKO_BIN=$PWD/.tools/meko-$VER/bin/meko MEKO_HOME=$PWD/.meko-data"
