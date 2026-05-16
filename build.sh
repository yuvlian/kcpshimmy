#!/usr/bin/env bash
set -euo pipefail

ZIG=${ZIG:-zig}

SRC="ikcp.c"
OUTDIR="lib"

LINUX_FLAGS=(
  -shared
  -O3
  -DNDEBUG
  -s
  -flto
  -fomit-frame-pointer
  -ffunction-sections
  -fdata-sections
)

COMMON_FLAGS=(
  -shared
  -O3
  -DNDEBUG
  -s
  -fomit-frame-pointer
  -ffunction-sections
  -fdata-sections
)

echo "building linux x86_64"
$ZIG cc "$SRC" \
  "${LINUX_FLAGS[@]}" \
  -target x86_64-linux-gnu \
  -Wl,--gc-sections \
  -o "$OUTDIR/libikcp_linux_x64.so"

echo "building linux arm64"
$ZIG cc "$SRC" \
  "${LINUX_FLAGS[@]}" \
  -target aarch64-linux-gnu \
  -Wl,--gc-sections \
  -o "$OUTDIR/libikcp_linux_arm64.so"

echo "building win x86_64"
$ZIG cc "$SRC" \
  "${COMMON_FLAGS[@]}" \
  -target x86_64-windows-gnu \
  -Wl,--gc-sections \
  -o "$OUTDIR/ikcp_windows_x64.dll"

echo "building win arm64"
$ZIG cc "$SRC" \
  "${COMMON_FLAGS[@]}" \
  -target aarch64-windows-gnu \
  -Wl,--gc-sections \
  -o "$OUTDIR/ikcp_windows_arm64.dll"

echo "building macos x86_64"
$ZIG cc "$SRC" \
  "${COMMON_FLAGS[@]}" \
  -target x86_64-macos \
  -Wl,--gc-sections\
  -o "$OUTDIR/libikcp_macos_x64.dylib"

echo "building macos arm64"
$ZIG cc "$SRC" \
  "${COMMON_FLAGS[@]}" \
  -target aarch64-macos \
  -Wl,--gc-sections \
  -o "$OUTDIR/libikcp_macos_arm64.dylib"

echo "done!"
