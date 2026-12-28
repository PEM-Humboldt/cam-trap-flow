# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Verifica el ejecutable único de CamTrapFlow y su ventana principal."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

from PyInstaller.archive.readers import CArchiveReader


LAUNCHER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAUNCHER_ROOT))

from launcher_runtime import LaunchMonitor, LaunchState, windows_file_version  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def main() -> None:
    """Comprueba el contenido empaquetado y, si se solicita, inicia la ventana."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    parser.add_argument(
        "--executable",
        type=Path,
        default=LAUNCHER_ROOT / "dist" / "CamTrapFlow.exe",
        help="Ruta del ejecutable que se validará.",
    )
    args = parser.parse_args()

    executable = args.executable.resolve()
    if not executable.is_file():
        raise AssertionError(f"No se encontró el ejecutable final: {executable}")
    archive = CArchiveReader(str(executable))
    manifest = json.loads(archive.extract("suite_manifest.json"))
    expected_manifest = json.loads(
        (LAUNCHER_ROOT / "suite_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest == expected_manifest, "El manifiesto incluido difiere del proyecto."
    version = manifest["suite"]["version"]
    assert windows_file_version(executable) == version, "Versión del launcher incorrecta."
    for module in manifest["modules"]:
        binary = archive.extract(f"modules\\{module['target']}")
        assert len(binary) == module["bytes"], module["target"]
        assert hashlib.sha256(binary).hexdigest().upper() == module["sha256"], module["target"]
    for document in manifest["legal_files"]:
        source = LAUNCHER_ROOT.parent / document["source"]
        assert archive.extract(f"legal\\{document['target']}") == source.read_bytes(), source

    result = {
        "path": str(executable),
        "bytes": executable.stat().st_size,
        "sha256": sha256(executable),
        "version": version,
    }

    if args.run:
        process = subprocess.Popen([str(executable)], cwd=str(executable.parent))
        monitor = LaunchMonitor(process, timeout_seconds=90)
        try:
            while True:
                update = monitor.poll()
                if update.state is LaunchState.READY:
                    user32 = ctypes.windll.user32
                    user32.SendMessageW.argtypes = [
                        wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
                    ]
                    user32.SendMessageW.restype = wintypes.LPARAM
                    assert any(
                        user32.SendMessageW(update.window_handle, 0x007F, size, 0)
                        for size in (0, 1, 2)
                    ), "La ventana de CamTrapFlow no tiene icono asignado."
                    result["startup_seconds"] = round(update.elapsed_seconds, 2)
                    break
                if update.state is LaunchState.EARLY_EXIT:
                    raise AssertionError(
                        f"CamTrapFlow terminó antes de abrir; código {update.exit_code}."
                    )
                if update.state is LaunchState.TIMEOUT:
                    raise AssertionError("CamTrapFlow no mostró su ventana en 90 segundos.")
                time.sleep(0.2)
        finally:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    print(result)


if __name__ == "__main__":
    main()
