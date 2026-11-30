from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from database import supabase

app = FastAPI(title="PLOTS Backend API")

# Allow your React frontend to talk to FastAPI
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",  # Vite default
        "http://localhost:3000",  # Create React App default
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def health_check():
    return {"status": "online", "message": "PLOTS FastAPI backend is running"}

@app.get("/test-db")
def test_database_connection():
    response = supabase.table("user_account").select("user_id, username, role").execute()
    return {"connected": True, "users": response.data}