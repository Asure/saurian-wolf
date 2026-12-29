@echo off
rem Builds the Wolf port from your own ROM sets.  Put them in the roms folder.
setlocal
cd /d "%~dp0"
set PYVER=3.12.10
set PYZIP=python-%PYVER%-embed-amd64.zip
set PYSHA=4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3
if exist python\python.exe goto build

echo Downloading Python %PYVER% from python.org (11 MB, first run only)...
curl -fL -o %PYZIP% https://www.python.org/ftp/python/%PYVER%/%PYZIP%
if errorlevel 1 goto nodownload
certutil -hashfile %PYZIP% SHA256 | findstr /i /c:%PYSHA% >nul
if errorlevel 1 goto badsum
if not exist python mkdir python
tar -xf %PYZIP% -C python
if errorlevel 1 goto nounpack
del %PYZIP%

:build
python\python.exe tools\build.py %*
set RC=%errorlevel%
echo.
pause
exit /b %RC%

:nodownload
echo Could not download Python. Check your internet connection.
goto fail
:badsum
echo The Python download does not match its checksum: not using it.
del %PYZIP%
goto fail
:nounpack
echo Could not unpack Python.
:fail
pause
exit /b 1
