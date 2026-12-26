"""使用固定版本工具生成便携 EXE，将 Node 官方 ZIP 和 pnpm 原始发行包一同嵌入。"""

from pathlib import Path
import subprocess
import sys

from build_desktop import Build
from build_environment import NODE, PNPM, download


def main():
    """仅打包工具本身，使用和目标机相同的镜像与摘要校验规则。"""
    folder = Path(__file__).resolve().parent
    job = Build(folder.parent, check=True, install=False)
    args = [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", "--onefile",
            "--windowed", "--name", "HarnessBuilder", "--distpath", str(folder),
            "--specpath", str(folder / "build"), "--workpath", str(folder / "build/work")]
    for asset in [NODE + ".zip", PNPM + ".tgz"]:
        print("核对内置文件", asset, flush=True)
        source = download(job, asset)
        args.extend(["--add-data", f"{source};assets"])
    subprocess.run([*args, str(folder / "build_desktop.py")], cwd=folder, check=True)


if __name__ == "__main__":
    main()
