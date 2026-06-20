@echo off
REM ============================================================
REM run_pipeline.bat — Wrapper script for Windows Task Scheduler
REM ============================================================
REM
REM PURPOSE:
REM   Runs the job market pipeline using the virtual environment's Python.
REM   Designed to be triggered by Windows Task Scheduler at 2:00 AM daily.
REM
REM SETUP:
REM   1. Edit the PROJECT_DIR path below to match YOUR project location
REM   2. Point Task Scheduler at this .bat file
REM   3. Set "Start in" to your project directory
REM
REM ============================================================

REM ---- EDIT THIS PATH to match your project location ----
set PROJECT_DIR=C:\development\companies\vibe coding projects\vibe coding 4\job-market-pipeline
REM ---- Change to project directory (handles cross-drive paths) ----
cd /d "%PROJECT_DIR%"

REM ---- Run the pipeline using the venv's Python ----
"%PROJECT_DIR%\venv\Scripts\python.exe" main.py
