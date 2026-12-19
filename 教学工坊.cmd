@echo off
setlocal
pushd "%~dp0"
set MDPRO3_MEMORY_KEY=
python -X utf8 headless\studio.py
if errorlevel 1 pause
popd
