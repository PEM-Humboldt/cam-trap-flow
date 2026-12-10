"""Configuración de empaquetado de WI2CamtrapDP para Windows."""

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.building.build_main import Analysis, PYZ, EXE
import sys

hiddenimports = ["frictionless", "PyQt5.QtPrintSupport"]

# Dependencias opcionales ajenas al flujo de conversión.
excluded_modules = [
    "IPython",
    "PIL",
    "PyQt6",
    "PySide2",
    "PySide6",
    "_tkinter",
    "ipykernel",
    "ipywidgets",
    "jupyter_client",
    "jupyter_core",
    "matplotlib",
    "nbformat",
    "notebook",
    "pyarrow",
    "scipy",
    "tkinter",
    "zmq",
]

datas = [
    ("ui/camtrapdp.ui", "ui"),
    ("assets", "assets"),
    ("camtrapdp/schemas", "camtrapdp/schemas"),
] + collect_data_files("frictionless")

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excluded_modules,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="WI2CamtrapDP",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon="assets/app_icon.ico" if sys.platform.startswith("win") else None,
    version="assets/version_info.txt" if sys.platform.startswith("win") else None,
)

