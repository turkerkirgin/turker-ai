# PyInstaller recipe: pyinstaller packaging/turkerai.spec
# A folder, not a single exe: it starts faster and virus scanners distrust it less.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH).parent
sys.path.insert(0, str(root))
from turkerai import __version__

datas = [(str(root / "turkerai" / "static"), "turkerai/static"), (str(root / "turkerai" / "data"), "turkerai/data")]
binaries, hidden = [], []
for package in ("ddgs", "primp"):   # ddgs loads its search engines by name
    more_datas, more_binaries, more_hidden = collect_all(package)
    datas += more_datas
    binaries += more_binaries
    hidden += more_hidden

analysis = Analysis([str(root / "packaging" / "launcher.py")], pathex=[str(root)], datas=datas, binaries=binaries,
                    hiddenimports=hidden, excludes=["tkinter", "pytest", "IPython", "matplotlib"])
icon = str(root / "packaging" / "icon.ico") if sys.platform == "win32" else None
program = EXE(PYZ(analysis.pure), analysis.scripts, exclude_binaries=True, name="TurkerAI", console=False, icon=icon)
folder = COLLECT(program, analysis.binaries, analysis.datas, name="TurkerAI")
if sys.platform == "darwin":
    BUNDLE(folder, name="TurkerAI.app", bundle_identifier="com.github.turkerkirgin.turkerai", version=__version__,
           icon=str(root / "turkerai" / "static" / "icon.png"), info_plist={"LSUIElement": False})
