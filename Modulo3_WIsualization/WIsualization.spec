# Especificación reproducible del ejecutable de WIsualization.

import sys

block_cipher = None

a = Analysis(
    ['src/humboldt_viz/__main__.py'],
    pathex=['src'],
    binaries=[],
    datas=[
        ('src/humboldt_viz/resources', 'humboldt_viz/resources'),
    ],
    hiddenimports=[
        'matplotlib.backends.backend_qt5agg',
        'PyQt5.sip',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'IPython',
        'PyQt6',
        'PySide2',
        'PySide6',
        '_tkinter',
        'ipykernel',
        'jupyter_client',
        'jupyter_core',
        'notebook',
        'pytest',
        'tkinter',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name='WIsualization',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon='src/humboldt_viz/resources/icons/app.ico',
    version=(
        'src/humboldt_viz/resources/version_info.txt'
        if sys.platform.startswith('win')
        else None
    ),
)
