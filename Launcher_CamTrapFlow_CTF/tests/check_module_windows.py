# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Prueba opcional de apertura real de los tres ejecutables finales."""

from __future__ import annotations

import argparse
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path


LAUNCHER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAUNCHER_ROOT))

from launcher_runtime import (  # noqa: E402
    LaunchRegistry,
    LaunchState,
    find_manifest,
    inspect_module,
    load_module_specs,
    observe_process,
)


def stop_test_processes(root_pid: int, known_pids: set[int]) -> None:
    """Cierra únicamente el árbol iniciado por esta prueba."""
    known_pids.update(observe_process(root_pid).process_ids)
    for pid in sorted(known_pids, reverse=True):
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--run",
        action="store_true",
        help="Confirma que se desea abrir y cerrar los tres módulos reales.",
    )
    args = parser.parse_args()
    if not args.run:
        raise SystemExit("Use --run para ejecutar la prueba controlada.")

    user32 = ctypes.windll.user32
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = wintypes.LPARAM
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    expected_titles = {
        "img2wi": "Img2WI",
        "wi2camtrapdp": "WI2CamtrapDP",
        "wisualization": "WIsualization",
    }
    manifest_path = find_manifest()
    for spec in load_module_specs(manifest_path):
        inspection = inspect_module(spec, manifest_path)
        if not inspection.available:
            raise RuntimeError(f"{spec.name}: {inspection.error}")

        registry = LaunchRegistry()
        monitor = registry.start(spec.module_id, inspection.path, timeout_seconds=60)
        known_pids = {monitor.process.pid}
        started_at = time.monotonic()
        try:
            while True:
                known_pids.update(observe_process(monitor.process.pid).process_ids)
                update = monitor.poll()
                if update.state is LaunchState.READY:
                    hwnd = update.window_handle
                    title = ctypes.create_unicode_buffer(256)
                    user32.GetWindowTextW(hwnd, title, len(title))
                    assert expected_titles[spec.module_id] in title.value, title.value
                    has_icon = hwnd and any(
                        user32.SendMessageW(hwnd, 0x007F, size, 0) for size in (0, 1, 2)
                    )
                    if not has_icon and update.elapsed_seconds < 60:
                        time.sleep(0.2)
                        continue
                    assert has_icon, f"{spec.name}: la ventana no tiene icono."
                    assert not user32.GetWindowLongW(hwnd, -20) & 0x80, (
                        f"{spec.name}: la ventana está marcada como ventana auxiliar."
                    )
                    print(
                        f"OK {spec.name} {spec.version}: ventana visible en "
                        f"{update.elapsed_seconds:.2f} s (PID {update.pid})."
                    )
                    break
                if update.state is LaunchState.EARLY_EXIT:
                    raise RuntimeError(
                        f"{spec.name} terminó con código {update.exit_code} antes de abrir."
                    )
                if update.state is LaunchState.TIMEOUT:
                    raise RuntimeError(f"{spec.name} no mostró una ventana en 60 segundos.")
                if time.monotonic() - started_at > 65:
                    raise RuntimeError(f"{spec.name}: límite de seguridad agotado.")
                time.sleep(0.2)
        finally:
            stop_test_processes(monitor.process.pid, known_pids)
            time.sleep(0.5)


if __name__ == "__main__":
    main()

