@echo off
rem Makes the briefing for yesterday, once. Point Windows Task Scheduler at this file.
rem To open InsightHub, use "Start InsightHub.bat" instead.
cd /d "%~dp0"
if not exist data mkdir data

rem Python comes from the Anaconda environment "py312".
set "PY=%USERPROFILE%\anaconda3\envs\py312"
set "PATH=%PY%;%PY%\Library\bin;%PY%\Scripts;%PATH%"
set PYTHONNOUSERSITE=1

echo Making the briefing for yesterday. This takes a few minutes, and the window closes when it is done.
python -m insighthub briefing >> data\briefing.log 2>&1
