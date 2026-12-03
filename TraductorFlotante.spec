# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
import os

_icon = os.path.join(os.getcwd(), "assets", "icono_traductor.ico")

datas = []
binaries = []
hiddenimports = ['win32api', 'win32con', 'win32gui', 'pyperclip']

tmp_ret = collect_all('deep_translator')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pystray')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]

hiddenimports += ['pynput.keyboard._win32', 'pynput.mouse._win32']

datas += [(_icon, '.')]

a = Analysis(
    [os.path.join('src','traductor.py')],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['torch', 'torchvision', 'torchaudio', 'scipy', 'numpy', 'pandas', 'sklearn', 'matplotlib', 'tensorflow', 'cv2', 'scrapy', 'lxml', 'sqlalchemy', 'botocore', 'boto3', 'openpyxl', 'pyarrow', 'transformers', 'grpc', 'av', 'soundfile', 'nltk', 'rich', 'jinja2', 'openai', 'onnxruntime', 'anyio', 'websockets', 'pydantic', 'jiter', 'httpx_aiohttp'],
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
    name='TraductorFlotante',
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
    icon=_icon,
)
