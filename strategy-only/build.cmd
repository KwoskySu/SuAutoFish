@echo off
setlocal
pushd "%~dp0"
if not exist "out" mkdir "out"
set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (echo .NET Framework x64 compiler not found & popd & exit /b 2)
"%CSC%" /nologo /codepage:65001 /optimize+ /debug- /target:exe /platform:x64 /out:out\SuAutoFish-Strategy-0.1.3.exe /reference:System.Web.Extensions.dll /resource:src\maapetit\agent\action\pond_flick_plus.py,pond_flick_plus.py /resource:src\maapetit\agent\pond_plus_boost.py,pond_plus_boost.py /resource:src\maapetit\agent\pond_plus_vision.py,pond_plus_vision.py /resource:src\legacy\pond_flick_plus.py,v012.pond_flick_plus.py /resource:src\legacy\pond_plus_boost.py,v012.pond_plus_boost.py /resource:src\legacy\pond_plus_vision.py,v012.pond_plus_vision.py /resource:LICENSE,LICENSE /resource:src\stock\beta7-main.py,stock7.main.py /resource:src\stock\beta7-inland_lake_fishing.py,stock7.inland_lake_fishing.py /win32manifest:src\app.manifest /resource:src\stock\main.py,stock.main.py /resource:src\stock\inland_lake_fishing.py,stock.inland_lake_fishing.py src\Catalog.cs src\Host.cs src\InstallPath.cs src\Install.cs
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
