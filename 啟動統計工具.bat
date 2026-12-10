@echo off
rem Artifact stats tool (live). Double-click to start.
rem Runs in the background (no console window) and opens the main page in the browser.
rem Errors are written to the log folder: data\logs (see the main page, tab "run").
cd /d "%~dp0app"
start "" pythonw main.py %*
