# -*- mode: python ; coding: utf-8 -*-


import os

_datas = [('code', 'code'), ('data', 'data'), ('web', 'web')]
if os.path.isdir('images'):
    _datas.append(('images', 'images'))

a = Analysis(
    ['code/bot.py'],
    pathex=[],
    binaries=[],
    datas=_datas,
    hiddenimports=['easyocr', 'cv2', 'numpy', 'mss', 'psutil', 'flask', 'PIL', 'pyautogui', 'webview'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='SpaceTycoonBot',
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
    icon=['MT2RebirthBot-icon-1.ico'],
)
