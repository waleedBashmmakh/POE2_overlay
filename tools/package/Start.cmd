@echo off
rem Starts the overlay in the tray, without a console window.
start "" /d "%~dp0" "%~dp0runtime\pythonw.exe" start.py
