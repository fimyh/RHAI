@echo off
setlocal
cd /d "%~dp0"

where uv >nul 2>&1
if errorlevel 1 (
    echo [ERROR] uv not found on PATH. Install: https://docs.astral.sh/uv/
    exit /b 1
)

rem Local MongoDB install (no Docker in the dev flow).
set "MONGOD=F:\MongoDB\mongodb\bin\mongod.exe"
set "MONGODB_DATA=F:\MongoDB\data"

call :port_open
if not errorlevel 1 (
    echo MongoDB already listening on 27017, reusing it.
    goto :backend
)

if not exist "%MONGOD%" (
    echo [ERROR] mongod not found: %MONGOD%
    exit /b 1
)
if not exist "%MONGODB_DATA%" mkdir "%MONGODB_DATA%"

echo Starting local MongoDB from %MONGOD% ...
start "RHAI mongod" /min "%MONGOD%" --dbpath "%MONGODB_DATA%" --bind_ip 127.0.0.1 --port 27017

echo Waiting for port 27017 ...
set /a tries=0
:wait
call :port_open
if not errorlevel 1 goto :backend
set /a tries+=1
if %tries% geq 30 (
    echo [ERROR] MongoDB did not open port 27017 within 30s. Check the "RHAI mongod" window.
    exit /b 1
)
timeout /t 1 /nobreak >nul
goto :wait

:backend
echo Starting conversion worker...
start "RHAI worker" /d "%~dp0backend" cmd /k uv run python -m app.worker

echo Starting API on http://127.0.0.1:8000 ...
start "RHAI api" /d "%~dp0backend" cmd /k uv run uvicorn app.main:app --reload

where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] npm not found on PATH. Install Node.js.
    exit /b 1
)

if not exist "%~dp0frontend\node_modules" (
    echo Installing frontend dependencies...
    pushd "%~dp0frontend"
    call npm install
    popd
)

echo Starting frontend on http://localhost:3000 ...
start "RHAI frontend" /d "%~dp0frontend" cmd /k npm run dev

echo.
echo Started: MongoDB, worker, API (:8000), frontend (:3000). Close the windows to stop.
endlocal
exit /b 0

:port_open
netstat -ano | findstr ":27017" | findstr "LISTENING" >nul
if errorlevel 1 (exit /b 1) else (exit /b 0)
