# -*- mode: python ; coding: utf-8 -*-
# macOS 打包配置 / macOS bundle configuration.
# 与 Windows 的两份 spec 相比：不做 UPX 压缩、不过滤 Windows 的 ICU DLL、增加 BUNDLE 段。
# Differences from the Windows specs: no UPX, no Windows ICU filtering, plus a BUNDLE step.
import os

from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.hooks import collect_submodules

datas = []
binaries = []
hiddenimports = []
hiddenimports += collect_submodules('serial')
tmp_ret = collect_all('cv2')
datas += tmp_ret[0]
binaries += tmp_ret[1]
hiddenimports += tmp_ret[2]

APP_PY = os.path.normpath(os.path.join(SPECPATH, '..', 'app.py'))

a = Analysis(
    [APP_PY],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # 本程序只使用 QtWidgets，排除这几块可以省下约 300 MB。
    # This program only uses QtWidgets; these excludes save roughly 300 MB.
    excludes=[
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineWidgets',
        'PySide6.QtWebEngineQuick',
        'PySide6.QtWebChannel',
        'PySide6.QtPdf',
        'PySide6.QtPdfWidgets',
        'PySide6.QtQuick',
        'PySide6.QtQuick3D',
        'PySide6.QtQml',
        'PySide6.QtMultimedia',
        'PySide6.Qt3DCore',
        'tkinter',
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='XiaoYRobot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=True,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='XiaoYRobot',
)

app = BUNDLE(
    coll,
    name='XiaoYRobot.app',
    icon=None,
    bundle_identifier='com.xiaoyrobot.classroom',
    info_plist={
        'CFBundleName': 'XiaoYRobot',
        'CFBundleDisplayName': '小Y机械臂视觉控制台',
        'CFBundleShortVersionString': '1.1',
        'CFBundleVersion': '1.1',
        # 没有这一项，macOS 连摄像头授权弹窗都不会出现。
        # Without this key macOS never even shows the camera permission prompt.
        'NSCameraUsageDescription': '课堂程序需要使用摄像头识别红色物块并完成坐标标定。',
        'NSHighResolutionCapable': True,
        'LSMinimumSystemVersion': '11.0',
        'NSHumanReadableCopyright': 'XiaoYRobot classroom kit',
    },
)
