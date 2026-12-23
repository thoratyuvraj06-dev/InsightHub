@echo off
rem Double-click this file to open InsightHub.
rem The first time it also installs the Python packages and tests the program.
title InsightHub
cd /d "%~dp0"
if not exist data mkdir data
rem "Open dashboard.bat" calls this file with the word dashboard.
set "OPEN=%~1"
if "%OPEN%"=="" set "OPEN=office"

rem Python comes from the Anaconda environment "py312". "conda activate py312" adds these folders too.
set "PY=%USERPROFILE%\anaconda3\envs\py312"
set "PATH=%PY%;%PY%\Library\bin;%PY%\Scripts;%PATH%"
rem Ignore Python packages that were installed for other projects.
set PYTHONNOUSERSITE=1
if not exist "%PY%\python.exe" goto no_python

rem Skip the installation when this same list of packages was installed before.
copy /b /y requirements.txt+requirements-dashboard.txt data\packages.txt > nul
set "DONE=%PY%\insighthub-packages.txt"
if not exist "%DONE%" goto install
fc /b data\packages.txt "%DONE%" > nul
if not errorlevel 1 goto open

:install
echo.
echo Step 1 of 2. Installing the packages, about 120 MB. This can take several minutes.
echo.
python -m pip install -r requirements-dashboard.txt --log data\setup.log
if errorlevel 1 goto failed

echo.
echo Step 2 of 2. Testing the program with sample data.
python -m insighthub.demo >> data\setup.log 2>&1
if errorlevel 1 goto failed
copy /y data\packages.txt "%DONE%" > nul

:open
rem The installation went well, so its long log is not needed any more.
if exist data\setup.log del data\setup.log > nul 2>&1
rem The first time, and after config\sources.yaml changed, test every news source in the background.
rem The result is in data\check.txt.
if not exist data\sources-tested.yaml goto test
fc /b config\sources.yaml data\sources-tested.yaml > nul
if not errorlevel 1 goto show

:test
copy /y config\sources.yaml data\sources-tested.yaml > nul
start "" /b cmd /c "python -m insighthub check > data\check.txt 2>&1"

:show
echo.
echo Opening InsightHub in your browser. Keep this window open while you use it.
echo To stop InsightHub, close this window.
echo.
python -m insighthub %OPEN%
if errorlevel 1 pause
exit /b

:no_python
echo.
echo The Anaconda environment "py312" was not found here: %PY%
echo Open Anaconda Prompt, run the next line, then double-click this file again.
echo     conda create -n py312 python=3.12
pause
exit /b 1

:failed
echo.
echo That step did not work. The details are in data\setup.log.
pause
exit /b 1
