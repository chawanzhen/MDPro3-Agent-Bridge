@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0.." || exit /b 1
set "MDPRO3_MEMORY_KEY="
set "PYTHONUTF8=1"
if exist "python\python313._pth" if exist "..\开始使用.exe" (
    if /i "%1"=="studio" if exist "headless\local-settings.json" (
        "python\python.exe" -X utf8 headless\studio.py
        goto done
    )
    start "" "..\开始使用.exe"
    goto done
)
set "probe=import sys; sys.exit(sys.version_info < (3,12) or sys.maxsize <= 2**32)"
py -3 -c "%probe%" >nul 2>&1
if not errorlevel 1 (
    py -3 -X utf8 headless\install.py --%1
    goto done
)
python -c "%probe%" >nul 2>&1
if not errorlevel 1 (
    python -X utf8 headless\install.py --%1
    goto done
)
echo 需要 64 位 Python 3.12 或更新版本。安装时请保留 Tcl/Tk 和 Python 启动器。
echo https://www.python.org/downloads/windows/
choice /C YN /M "打开 Python 官方下载页？"
if not errorlevel 2 start "" "https://www.python.org/downloads/windows/"
popd
exit /b 1
:done
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
popd
exit /b %rc%
