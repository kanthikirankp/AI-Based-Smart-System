@echo off
title Smart Question Paper Balancer
echo ============================================================
echo   Smart Question Paper Balancer - AI-Powered Exam Generator
echo ============================================================
echo Starting FastAPI backend on http://127.0.0.1:8000 ...
start "Smart Balancer Backend" cmd /k "cd /d "%~dp0backend" && .venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload"

timeout /t 3 /nobreak >nul
echo Starting React + Vite frontend on http://localhost:5173 ...
start "Smart Balancer Frontend" cmd /k "cd /d "%~dp0frontend" && npm.cmd run dev"

echo.
echo Both servers are launching!
echo Open: http://localhost:5173
echo Demo Login: teacher@smartbalancer.edu / Teacher@123
pause
