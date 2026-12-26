"""DeepSeek Harness 内置 Python 的唯一扩展入口。安装目录包含代码和依赖，用户数据沿用本机数据库。"""
import sys
import os
from pathlib import Path
import site


def main():
    """隔离解释器不读取用户 site-packages；两种子进程共用随安装包交付的依赖。"""
    folder = Path(__file__).resolve().parent
    sys.path.insert(0, str(folder))
    # Harness 的 Python 也提供若干同名科学计算包；插件优先使用本次锁定的依赖及 DLL。
    vendor = os.path.abspath(os.getenv("ZBRAIN_DESKTOP_VENDOR", str(folder / "vendor")))
    site.addsitedir(vendor)
    sys.path.remove(vendor)
    sys.path.insert(1, vendor)
    if sys.argv[1:] == ["mcp"]:
        import mcp
        mcp.main()
    elif sys.argv[1:] == ["worker"]:
        from worker import run
        run()
    elif sys.argv[1:] == ["manage"]:
        from manager import main as manage
        manage()
    elif sys.argv[1:] == ["skills"]:
        from hosted import run
        run()
    else:
        raise SystemExit("Expected worker, manage, skills or mcp")


if __name__ == "__main__":
    main()
