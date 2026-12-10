"""Configuración de empaquetado de Img2WI para Windows."""
from os import environ

datas = []
binaries = []
hiddenimports = []

binaries += [(environ.get("CAMTRAPFLOW_BUILD_FFMPEG", "app/bin/ffmpeg.exe"), ".")]
datas += [
    ("resources/icons/app_icon.png", "resources/icons"),
    ("resources/icons/logo_humboldt.png", "resources/icons"),
]

block_cipher = None

a = Analysis(
    ['app/main.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='Img2WI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon='resources/icons/app_icon.png',
    version='resources/version_info.txt',
)
