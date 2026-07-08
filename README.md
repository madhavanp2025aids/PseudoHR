# PseudoHR

A full-stack interview prep app with a React frontend, Flask backend, and SQLite history storage.

## Run locally

1. Install Python dependencies:

```powershell
cd c:\Users\Tmc\Desktop\interview_preparation
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

2. Install Node dependencies:

```powershell
cd c:\Users\Tmc\Desktop\interview_preparation
$env:Path = "C:\Program Files\nodejs;" + $env:Path
npm install
```

3. Build the frontend:

```powershell
npm run build
```

4. Start the backend server:

```powershell
.venv\Scripts\python.exe app.py
```

5. Open the app in your browser:

- http://127.0.0.1:5000

## Notes

- The Flask app now serves the built React frontend from `dist/`.
- API endpoints are available under `/api/*`.
- SQLite stores practice responses in `interview.db`.
