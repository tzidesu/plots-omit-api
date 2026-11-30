import os
from fastapi import FastAPI
from dotenv import load_dotenv
from supabase import create_client, Client

# Load variables from .env
load_dotenv()

url: str = os.environ.get("SUPABASE_URL")
key: str = os.environ.get("SUPABASE_SERVICE_KEY")
supabase: Client = create_client(url, key)

app = FastAPI(title="PLOTS Backend API")

@app.get("/")
def health_check():
    return {"status": "online", "message": "PLOTS FastAPI backend is running"}

@app.get("/test-db")
def test_database_connection():
    # Fetches rows from your user_account table to prove FastAPI can talk to Supabase
    response = supabase.table("user_account").select("user_id, username, role").execute()
    return {"connected": True, "users": response.data}