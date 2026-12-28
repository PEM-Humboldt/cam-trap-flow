# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pruebas del motor no bloqueante de lanzamiento de CamTrapFlow."""

from __future__ import annotations

import sys
from pathlib import Path


LAUNCHER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAUNCHER_ROOT))

from launcher_runtime import (  # noqa: E402
    LaunchMonitor,
    LaunchState,
    ProcessObservation,
    find_manifest,
    inspect_module,
    load_module_specs,
)


class FakeProcess:
    """Sustituto mínimo de Popen para probar transiciones sin abrir programas."""

    def __init__(self, pid: int = 4321, exit_code: int | None = None) -> None:
        self.pid = pid
        self.exit_code = exit_code

    def poll(self) -> int | None:
        return self.exit_code


class FakeClock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value


def main() -> None:
    manifest_path = find_manifest()
    specs = load_module_specs(manifest_path)
    inspections = [inspect_module(spec, manifest_path) for spec in specs]
    assert [item.spec.name for item in inspections] == [
        "Img2WI",
        "WI2CamtrapDP",
        "WIsualization",
    ]
    assert all(item.available for item in inspections), inspections
    assert [item.observed_version for item in inspections] == [
        "1.1.0",
        "1.1.0",
        "1.1.0",
    ]
    assert all("\\dist\\" in str(item.path) for item in inspections)

    clock = FakeClock()
    running = FakeProcess()
    monitor = LaunchMonitor(
        running,
        timeout_seconds=10,
        observer=lambda pid: ProcessObservation(frozenset({pid})),
        clock=clock,
    )
    assert monitor.poll().state is LaunchState.STARTING
    clock.value = 1.25
    monitor._observer = lambda pid: ProcessObservation(frozenset({pid}), 9876)
    ready = monitor.poll()
    assert ready.state is LaunchState.READY
    assert ready.window_handle == 9876
    assert ready.elapsed_seconds == 1.25

    stopped = FakeProcess(exit_code=3)
    early_exit = LaunchMonitor(
        stopped,
        timeout_seconds=10,
        observer=lambda pid: ProcessObservation(frozenset()),
        clock=FakeClock(),
    ).poll()
    assert early_exit.state is LaunchState.EARLY_EXIT
    assert early_exit.exit_code == 3

    child_clock = FakeClock()
    child_clock.value = 2
    child_alive = LaunchMonitor(
        stopped,
        timeout_seconds=10,
        observer=lambda pid: ProcessObservation(frozenset({5555})),
        clock=child_clock,
    )
    assert child_alive.poll().state is LaunchState.STARTING

    timeout_clock = FakeClock()
    timeout_monitor = LaunchMonitor(
        running,
        timeout_seconds=5,
        observer=lambda pid: ProcessObservation(frozenset({pid})),
        clock=timeout_clock,
    )
    timeout_clock.value = 5
    assert timeout_monitor.poll().state is LaunchState.TIMEOUT

    print(
        "Verificación del lanzamiento: ejecutables finales, versiones y transiciones "
        "de inicio, ventana lista, cierre temprano y tiempo agotado."
    )


if __name__ == "__main__":
    main()
