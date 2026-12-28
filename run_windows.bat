@echo off
setlocal
if not exist .venv (
  py -3.11 -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist .env copy .env.example .env
echo.
echo Edit .env to add GEMINI_API_KEY and GROQ_API_KEY, then run:
echo .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
