# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from PyInstaller.utils.hooks import collect_submodules

APP_NAME = 'BRC wallet'
BASE_DIR = os.path.abspath(SPECPATH)
IS_WIN = sys.platform.startswith('win')
IS_MAC = sys.platform == 'darwin'

if IS_WIN:
    ICON_PATH = os.path.join(BASE_DIR, 'icons', 'brc-wallet.ico')
elif IS_MAC:
    ICON_PATH = os.path.join(BASE_DIR, 'icons', 'brc-wallet.icns')
else:
    ICON_PATH = None

hiddenimports = [
    'uvicorn.logging',
    'uvicorn.loops.auto',
    'uvicorn.loops.asyncio',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.http.h11_impl',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan.on',
    'uvicorn.lifespan.off',
    'python_multipart',
    'zxingcpp',
]
hiddenimports += collect_submodules('bitcoin_qr_tools')
hiddenimports += collect_submodules('urtypes')


a = Analysis(
    ['app_launcher.py'],
    pathex=[],
    binaries=[],
    datas=[('frontend', 'frontend'), ('icons', 'icons')],
    hiddenimports=hiddenimports,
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
    name=APP_NAME,
    icon=ICON_PATH,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

if IS_MAC:
    app = BUNDLE(
        exe,
        name=f'{APP_NAME}.app',
        icon=ICON_PATH,
        bundle_identifier='io.brc.wallet',
        info_plist={
            'CFBundleName': APP_NAME,
            'CFBundleDisplayName': APP_NAME,
            'CFBundleShortVersionString': '1.0.0',
            'CFBundleVersion': '1.0.0',
            'NSHighResolutionCapable': True,
        },
    )
