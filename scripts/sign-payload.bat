@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0sign-payload.ps1" %*
