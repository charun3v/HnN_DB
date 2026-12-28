@echo off
cd /d "%~dp0"
if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat
echo Starting Head and Neck Oncology Database & MDT System on http://127.0.0.1:8003/
python manage.py runserver 0.0.0.0:8003
pause
