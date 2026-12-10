# -*- mode: python ; coding: utf-8 -*-
"""Especificación del ejecutable único de CamTrapFlow."""

import json
from hashlib import file_digest
from pathlib import Path

SCRIPT_DIR = Path.cwd()
ASSETS_DIR = SCRIPT_DIR / 'assets'
REPOSITORY_ROOT = SCRIPT_DIR.parent

datas_list = []

if ASSETS_DIR.exists():
    if (ASSETS_DIR / 'icon.ico').exists():
        datas_list.append((str(ASSETS_DIR / 'icon.ico'), 'assets'))
    if (ASSETS_DIR / 'logo_humboldt.png').exists():
        datas_list.append((str(ASSETS_DIR / 'logo_humboldt.png'), 'assets'))
    if (ASSETS_DIR / 'logo_humboldt_footer.png').exists():
        datas_list.append((str(ASSETS_DIR / 'logo_humboldt_footer.png'), 'assets'))

if (SCRIPT_DIR / 'config.json').exists():
    datas_list.append((str(SCRIPT_DIR / 'config.json'), '.'))

manifest_path = SCRIPT_DIR / 'suite_manifest.json'
manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
module_metadata = {entry['target']: entry for entry in manifest['modules']}
datas_list.append((str(manifest_path), '.'))

module_sources = [
    (SCRIPT_DIR.parent / 'Modulo1_Img2WI' / 'dist' / 'Img2WI.exe', 'Img2WI.exe'),
    (SCRIPT_DIR.parent / 'Modulo2_WI2CamtrapDP' / 'dist' / 'WI2CamtrapDP.exe', 'WI2CamtrapDP.exe'),
    (SCRIPT_DIR.parent / 'Modulo3_WIsualization' / 'dist' / 'WIsualization.exe', 'WIsualization.exe'),
]
for source, target in module_sources:
    if not source.is_file():
        raise FileNotFoundError(f'Falta el ejecutable requerido: {source}')
    entry = module_metadata[target]
    with source.open('rb') as stream:
        actual_hash = file_digest(stream, 'sha256').hexdigest().upper()
    if source.stat().st_size != entry['bytes'] or actual_hash != entry['sha256']:
        raise ValueError(f'El manifiesto de {target} está desactualizado. Ejecute update_suite_manifest.py.')
    datas_list.append((str(source), 'modules'))

legal_sources = []
for entry in manifest['legal_files']:
    source = REPOSITORY_ROOT / entry['source']
    if not source.is_file():
        raise FileNotFoundError(f'Falta el aviso legal requerido: {source}')
    legal_sources.append((source, entry['target']))

block_cipher = None

a = Analysis(
    ['Lanzador.py'],
    pathex=[],
    binaries=[],
    datas=datas_list,
    hiddenimports=['tkinter', 'tkinter.ttk', 'tkinter.messagebox'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'numpy', 'pandas'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
a.datas += [(f'legal/{target}', str(source), 'DATA') for source, target in legal_sources]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='CamTrapFlow',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ASSETS_DIR / 'icon.ico') if (ASSETS_DIR / 'icon.ico').exists() else None,
    version=str(ASSETS_DIR / 'version_info.txt'),
)
