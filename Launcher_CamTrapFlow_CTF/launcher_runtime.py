# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Resolución, validación y supervisión de los módulos de CamTrapFlow."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable


CREATE_NO_WINDOW = 0x08000000
TH32CS_SNAPPROCESS = 0x00000002


class RuntimeConfigurationError(RuntimeError):
    """Indica que la suite instalada no es coherente con su manifiesto."""


@dataclass(frozen=True)
class ModuleSpec:
    """Metadatos aprobados de un ejecutable de la suite."""

    module_id: str
    name: str
    module_number: int
    version: str
    target: str
    expected_bytes: int
    source: str | None = None


@dataclass(frozen=True)
class ModuleInspection:
    """Resultado de verificar un módulo antes de presentarlo o iniciarlo."""

    spec: ModuleSpec
    path: Path
    available: bool
    observed_version: str | None
    error: str | None


@dataclass(frozen=True)
class ProcessObservation:
    """Procesos descendientes y ventana visible asociados a un lanzamiento."""

    process_ids: frozenset[int]
    window_handle: int | None = None


class LaunchState(str, Enum):
    """Estados observables durante el inicio de un módulo."""

    STARTING = "starting"
    READY = "ready"
    EARLY_EXIT = "early_exit"
    TIMEOUT = "timeout"


@dataclass(frozen=True)
class LaunchUpdate:
    """Estado puntual devuelto al bucle de eventos de la interfaz."""

    state: LaunchState
    elapsed_seconds: float
    pid: int
    exit_code: int | None = None
    window_handle: int | None = None


def application_root() -> Path:
    """Devuelve la carpeta visible que contiene la distribución o el código."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_root() -> Path:
    """Devuelve la carpeta de recursos internos de PyInstaller o del código."""
    return Path(getattr(sys, "_MEIPASS", application_root())).resolve()


def find_manifest() -> Path:
    """Localiza el manifiesto público/privado de la suite."""
    candidates = (
        application_root() / "suite_manifest.json",
        resource_root() / "suite_manifest.json",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise RuntimeConfigurationError(
        "No se encontró suite_manifest.json junto al launcher ni en sus recursos."
    )


def load_module_specs(manifest_path: Path | None = None) -> tuple[ModuleSpec, ...]:
    """Carga y valida los campos mínimos del manifiesto de módulos."""
    path = (manifest_path or find_manifest()).resolve()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeConfigurationError(f"No fue posible leer {path}: {error}") from error

    modules = payload.get("modules")
    if not isinstance(modules, list) or not modules:
        raise RuntimeConfigurationError("El manifiesto no declara módulos.")

    specs: list[ModuleSpec] = []
    for item in modules:
        try:
            spec = ModuleSpec(
                module_id=str(item["id"]),
                name=str(item["name"]),
                module_number=int(item["module_number"]),
                version=str(item["version"]),
                target=str(item["target"]),
                expected_bytes=int(item["bytes"]),
                source=str(item["source"]) if item.get("source") else None,
            )
        except (KeyError, TypeError, ValueError) as error:
            raise RuntimeConfigurationError(
                f"Entrada de módulo incompleta en {path}: {item!r}"
            ) from error
        if Path(spec.target).name != spec.target:
            raise RuntimeConfigurationError(
                f"Nombre de ejecutable no permitido: {spec.target}"
            )
        specs.append(spec)

    if len({spec.module_id for spec in specs}) != len(specs):
        raise RuntimeConfigurationError("El manifiesto contiene identificadores duplicados.")
    return tuple(sorted(specs, key=lambda spec: spec.module_number))


def resolve_module_path(spec: ModuleSpec, manifest_path: Path | None = None) -> Path:
    """Resuelve un módulo incorporado, instalado o compilado en desarrollo."""
    installed = application_root() / "modules" / spec.target
    if installed.is_file():
        return installed.resolve()

    packaged = resource_root() / "modules" / spec.target
    if packaged.is_file():
        return packaged.resolve()

    path = (manifest_path or find_manifest()).resolve()
    if not getattr(sys, "frozen", False) and spec.source:
        source = path.parent.parent / Path(spec.source)
        if source.is_file():
            return source.resolve()
    return installed.resolve()


class _FixedFileInfo(ctypes.Structure):
    _fields_ = [
        ("dwSignature", ctypes.c_uint32),
        ("dwStrucVersion", ctypes.c_uint32),
        ("dwFileVersionMS", ctypes.c_uint32),
        ("dwFileVersionLS", ctypes.c_uint32),
        ("dwProductVersionMS", ctypes.c_uint32),
        ("dwProductVersionLS", ctypes.c_uint32),
        ("dwFileFlagsMask", ctypes.c_uint32),
        ("dwFileFlags", ctypes.c_uint32),
        ("dwFileOS", ctypes.c_uint32),
        ("dwFileType", ctypes.c_uint32),
        ("dwFileSubtype", ctypes.c_uint32),
        ("dwFileDateMS", ctypes.c_uint32),
        ("dwFileDateLS", ctypes.c_uint32),
    ]


def windows_file_version(path: Path) -> str | None:
    """Lee FileVersion de un PE de Windows sin iniciar el ejecutable."""
    if os.name != "nt" or not path.is_file():
        return None
    version = ctypes.windll.version
    dummy = ctypes.c_uint32()
    size = version.GetFileVersionInfoSizeW(str(path), ctypes.byref(dummy))
    if not size:
        return None
    buffer = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(str(path), 0, size, buffer):
        return None
    pointer = ctypes.c_void_p()
    length = ctypes.c_uint()
    if not version.VerQueryValueW(buffer, "\\", ctypes.byref(pointer), ctypes.byref(length)):
        return None
    info = ctypes.cast(pointer, ctypes.POINTER(_FixedFileInfo)).contents
    parts = (
        info.dwFileVersionMS >> 16,
        info.dwFileVersionMS & 0xFFFF,
        info.dwFileVersionLS >> 16,
        info.dwFileVersionLS & 0xFFFF,
    )
    while len(parts) > 3 and parts[-1] == 0:
        parts = parts[:-1]
    return ".".join(str(part) for part in parts)


def inspect_module(spec: ModuleSpec, manifest_path: Path | None = None) -> ModuleInspection:
    """Comprueba existencia, tamaño y versión integrada del ejecutable."""
    path = resolve_module_path(spec, manifest_path)
    if not path.is_file():
        return ModuleInspection(spec, path, False, None, "Ejecutable no encontrado.")
    if path.stat().st_size != spec.expected_bytes:
        return ModuleInspection(
            spec,
            path,
            False,
            windows_file_version(path),
            "El tamaño del ejecutable no coincide con la versión aprobada.",
        )
    observed_version = windows_file_version(path)
    if observed_version and observed_version != spec.version:
        return ModuleInspection(
            spec,
            path,
            False,
            observed_version,
            f"Se esperaba la versión {spec.version} y se encontró {observed_version}.",
        )
    return ModuleInspection(spec, path, True, observed_version or spec.version, None)


class _ProcessEntry32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("cntUsage", ctypes.c_uint32),
        ("th32ProcessID", ctypes.c_uint32),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", ctypes.c_uint32),
        ("cntThreads", ctypes.c_uint32),
        ("th32ParentProcessID", ctypes.c_uint32),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_uint32),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def _windows_process_tree(root_pid: int) -> frozenset[int]:
    """Obtiene el proceso raíz y todos sus descendientes mediante Toolhelp32."""
    if os.name != "nt":
        return frozenset({root_pid})
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    kernel32.Process32FirstW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_ProcessEntry32W),
    ]
    kernel32.Process32NextW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_ProcessEntry32W),
    ]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    invalid_handle = ctypes.c_void_p(-1).value
    if snapshot in (None, invalid_handle):
        return frozenset({root_pid})
    relationships: list[tuple[int, int]] = []
    entry = _ProcessEntry32W()
    entry.dwSize = ctypes.sizeof(entry)
    try:
        if kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            while True:
                relationships.append((entry.th32ProcessID, entry.th32ParentProcessID))
                if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snapshot)

    process_ids = {root_pid}
    changed = True
    while changed:
        changed = False
        for pid, parent_pid in relationships:
            if parent_pid in process_ids and pid not in process_ids:
                process_ids.add(pid)
                changed = True
    existing = {pid for pid, _ in relationships}
    return frozenset(process_ids & existing)


def observe_process(root_pid: int) -> ProcessObservation:
    """Detecta descendientes y una ventana principal visible en Windows."""
    process_ids = _windows_process_tree(root_pid)
    if os.name != "nt":
        return ProcessObservation(process_ids)

    user32 = ctypes.windll.user32
    user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    user32.GetWindow.restype = ctypes.c_void_p
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    found: list[int] = []
    window_class = ctypes.create_unicode_buffer(256)
    gw_owner = 4
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    @callback_type
    def enum_callback(hwnd, _lparam):
        pid = ctypes.c_uint32()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in process_ids or not user32.IsWindowVisible(hwnd):
            return True
        # El diálogo de errores de PyInstaller es #32770 y puede no tener propietario.
        if (
            user32.GetClassNameW(hwnd, window_class, len(window_class))
            and window_class.value != "#32770"
            and not user32.GetWindow(hwnd, gw_owner)
            and user32.GetWindowTextLengthW(hwnd) > 0
        ):
            found.append(int(hwnd))
            return False
        return True

    user32.EnumWindows(enum_callback, 0)
    return ProcessObservation(process_ids, found[0] if found else None)


def focus_window(window_handle: int | None) -> bool:
    """Restaura y lleva al frente una ventana ya abierta cuando es posible."""
    if os.name != "nt" or not window_handle:
        return False
    user32 = ctypes.windll.user32
    user32.ShowWindow(window_handle, 9)  # SW_RESTORE
    return bool(user32.SetForegroundWindow(window_handle))


class LaunchMonitor:
    """Supervisa un proceso sin bloquear el bucle gráfico de Tkinter."""

    def __init__(
        self,
        process: subprocess.Popen,
        timeout_seconds: float,
        observer: Callable[[int], ProcessObservation] = observe_process,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.process = process
        self.timeout_seconds = timeout_seconds
        self._observer = observer
        self._clock = clock
        self._started_at = clock()
        self.window_handle: int | None = None

    def poll(self) -> LaunchUpdate:
        """Obtiene el estado actual sin realizar esperas activas."""
        elapsed = self._clock() - self._started_at
        observation = self._observer(self.process.pid)
        if observation.window_handle:
            self.window_handle = observation.window_handle
            return LaunchUpdate(
                LaunchState.READY,
                elapsed,
                self.process.pid,
                window_handle=observation.window_handle,
            )

        exit_code = self.process.poll()
        descendants = observation.process_ids - {self.process.pid}
        if exit_code is not None and not descendants:
            return LaunchUpdate(
                LaunchState.EARLY_EXIT,
                elapsed,
                self.process.pid,
                exit_code=exit_code,
            )
        if elapsed >= self.timeout_seconds:
            return LaunchUpdate(LaunchState.TIMEOUT, elapsed, self.process.pid)
        return LaunchUpdate(LaunchState.STARTING, elapsed, self.process.pid)


class LaunchRegistry:
    """Mantiene una única sesión conocida por módulo."""

    def __init__(self) -> None:
        self._sessions: dict[str, LaunchMonitor] = {}

    def active(self, module_id: str) -> LaunchMonitor | None:
        monitor = self._sessions.get(module_id)
        if monitor is None:
            return None
        observation = observe_process(monitor.process.pid)
        if monitor.process.poll() is None or observation.process_ids:
            if observation.window_handle:
                monitor.window_handle = observation.window_handle
            return monitor
        self._sessions.pop(module_id, None)
        return None

    def start(self, module_id: str, executable: Path, timeout_seconds: float) -> LaunchMonitor:
        """Inicia el ejecutable directamente, sin shell ni consola auxiliar."""
        process = subprocess.Popen(
            [str(executable)],
            cwd=str(executable.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        monitor = LaunchMonitor(process, timeout_seconds)
        self._sessions[module_id] = monitor
        return monitor
