#!/usr/bin/env bash
# Compila FFmpeg para Windows x64 desde un archivo fuente previamente verificado.
set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "Uso: bash build_ffmpeg_windows.sh ffmpeg-8.1.4.tar.xz CARPETA_NUEVA" >&2
    exit 2
fi

archive=$(realpath "$1")
if [[ ! -f "$archive" || "$(basename "$archive")" != ffmpeg-8.1.4.tar.xz ]]; then
    echo "Se requiere el archivo fuente oficial ffmpeg-8.1.4.tar.xz." >&2
    exit 2
fi

prefix=x86_64-w64-mingw32-
for tool in "${prefix}gcc" make sha256sum tar xz; do
    command -v "$tool" >/dev/null || { echo "Falta $tool." >&2; exit 2; }
done

mkdir -- "$2"
work=$(realpath "$2")
sha256sum "$archive" > "$work/fuente.sha256"
tar -xJf "$archive" -C "$work"
cd "$work/ffmpeg-8.1.4"

./configure \
    --target-os=mingw32 --arch=x86_64 --cross-prefix="$prefix" \
    --extra-ldflags=-static \
    --enable-gpl --enable-version3 --enable-static --disable-shared \
    --disable-autodetect --disable-x86asm --disable-network --disable-doc \
    --disable-ffplay --disable-ffprobe
make -j"${JOBS:-2}" ffmpeg.exe

cp ffmpeg.exe "$work/"
{
    "${prefix}gcc" --version | sed -n '1p'
    grep '^#define FFMPEG_CONFIGURATION ' config.h
    sha256sum ffmpeg.exe
} > "$work/BUILD_INFO_FFMPEG.txt"
