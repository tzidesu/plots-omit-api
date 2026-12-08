from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from database import supabase
from routers import schedules

app = FastAPI(
    title="PLOTS Backend API",
    version="1.0.0",
    description="Automated Timetable Plotting, Validation, and Publishing API for the OMIT Department.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",  # Vite default
        "http://127.0.0.1:5173",  # Vite loopback
        "http://localhost:3000",  # Create React App default
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(schedules.router)


@app.get("/", tags=["Health"])
def health_check():
    return {"status": "online", "message": "PLOTS FastAPI backend is running"}


@app.get("/test-db", tags=["Health"])
def test_database_connection():
    response = supabase.table("user_account").select("user_id, username, role").execute()
    return {"connected": True, "users": response.data}