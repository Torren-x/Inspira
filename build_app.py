"""带重试机制的打包脚本，用于规避 Windows Defender 文件锁定问题。"""
import shutil
import time
import functools
import sys
import os

_orig_copyfile = shutil.copyfile
_orig_copy2 = shutil.copy2


def _retry_wrapper(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        for attempt in range(30):
            try:
                return func(*args, **kwargs)
            except PermissionError:
                if attempt < 29:
                    time.sleep(0.3)
                else:
                    raise
    return wrapper


shutil.copyfile = _retry_wrapper(_orig_copyfile)
shutil.copy2 = _retry_wrapper(_orig_copy2)

if __name__ == "__main__":
    from PyInstaller.__main__ import run as pyi_run

    dist_dir = os.path.join(os.path.dirname(__file__), "dist", "Inspira")
    if os.path.isdir(dist_dir):
        shutil.rmtree(dist_dir, ignore_errors=True)

    pyi_run(["Inspira.spec", "--clean", "-y"])
