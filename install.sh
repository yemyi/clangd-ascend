#!/bin/bash
set -euo pipefail

# Install a local package archive.
# Usage: ./install.sh --package <archive> [--user] [--cann-path <path>]

INSTALL_DIR="${HOME}/.ascend-clangd"
PACKAGE=""
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CONFIG_ARGS=()
USER_MODE=false

# Parse arguments
while [[ $# -gt 0 ]]; do
    case "$1" in
        --package)
            [[ $# -ge 2 && -n "$2" ]] || { echo "ERROR: --package requires a path" >&2; exit 1; }
            PACKAGE="$2"
            shift 2
            ;;
        --user)
            USER_MODE=true
            shift
            ;;
        --cann-path)
            [[ $# -ge 2 && -n "$2" ]] || { echo "ERROR: --cann-path requires a path" >&2; exit 1; }
            CONFIG_ARGS+=(--cann-path "$2")
            shift 2
            ;;
        *)
            echo "Unknown option: $1"
            echo "Usage: install.sh --package <archive> [--user] [--cann-path <path>]"
            exit 1
            ;;
    esac
done

# ---------- validate and install ----------
if [[ ! -f "$PACKAGE" ]]; then
    echo "ERROR: pass --package <archive>; build a package with scripts/release.sh first." >&2
    exit 1
fi
STAGING=$(mktemp -d /tmp/ascend-clangd-install-XXXXXX)
trap 'rm -rf "$STAGING"' EXIT
tar xzf "$PACKAGE" -C "$STAGING"
for f in bin/clangd include/cce_stubs/{cce_stubs,cce_builtin_stubs,cce_intrinsic_stubs,cce_simt_stubs,stdint_stubs}.h; do
    if [[ ! -f "$STAGING/$f" ]]; then
        echo "ERROR: package is missing $f" >&2
        exit 1
    fi
done
if [[ -d "$STAGING/include/cce_stubs/cce" ]]; then
    echo "ERROR: this package contains an obsolete bundled CANN snapshot; rebuild from oss-release." >&2
    exit 1
fi
# Check the ELF itself before replacing an existing installation.
ARCH=$(uname -m)
case "$ARCH" in
    x86_64) MACHINE="Advanced Micro Devices X86-64" ;;
    aarch64) MACHINE="AArch64" ;;
    *) echo "ERROR: unsupported host architecture: $ARCH" >&2; exit 1 ;;
esac
if ! LC_ALL=C readelf -h "$STAGING/bin/clangd" | grep -Eq "Machine: +${MACHINE}$"; then
    echo "ERROR: package does not contain a Linux $ARCH clangd" >&2
    exit 1
fi

# Validate the SDK before replacing the installation. Only write editor
# settings once the binary and its headers are in place.
if $USER_MODE; then CONFIG_ARGS+=(--user); fi
python3 "$SCRIPT_DIR/scripts/config.py" "${CONFIG_ARGS[@]}" --check

chmod +x "$STAGING/bin/clangd"
mkdir -p "$INSTALL_DIR"
# Remove any SDK snapshot left by an earlier installation.
rm -rf "$INSTALL_DIR/include/cce_stubs/cce"
cp -af "$STAGING/." "$INSTALL_DIR/"
sha256sum "$PACKAGE" | cut -d' ' -f1 > "$INSTALL_DIR/.sha256"
echo "Installed to ${INSTALL_DIR}"

python3 "$SCRIPT_DIR/scripts/config.py" "${CONFIG_ARGS[@]}" \
    --clangd "$INSTALL_DIR/bin/clangd" --stubs-dir "$INSTALL_DIR/include/cce_stubs"

if $USER_MODE; then
    echo "Set your editor's clangd path to ${INSTALL_DIR}/bin/clangd"
else
    # Add to .gitignore
    touch .gitignore
    for entry in ".clangd" ".vscode/"; do
        grep -qxF "$entry" .gitignore 2>/dev/null || echo "$entry" >> .gitignore
    done
fi

echo ""
echo "Done! Restart clangd in your editor to apply."
echo "  VS Code: Ctrl+Shift+P -> 'clangd: Restart language server'"
