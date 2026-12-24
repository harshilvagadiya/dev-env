@echo off
python "%~dp0dev_env.py" %*
exit /b %errorlevel%
