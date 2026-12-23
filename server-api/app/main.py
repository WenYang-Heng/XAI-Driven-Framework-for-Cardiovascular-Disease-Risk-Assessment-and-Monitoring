from dotenv import load_dotenv

# Load .env before importing routers: services read environment variables at import time.
load_dotenv()

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

from app.services.clinical import NotFoundError
from app.routers import (  # noqa: E402
    action_plans,
    activity,
    admin,
    appointments,
    batch,
    chatbot,
    clinician,
    clinician_action_plans,
    health,
    history,
    models,
    patient_assessments,
    patients,
    predictions,
    profile,
    reminders,
)


app = FastAPI(
    title="Cardiovascular Risk API",
    description="Application API service for cardiovascular disease risk assessment and monitoring.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(action_plans.router)
app.include_router(chatbot.router)
app.include_router(models.router)
app.include_router(predictions.router)
app.include_router(batch.router)
app.include_router(history.router)
app.include_router(admin.router)
app.include_router(activity.router)
app.include_router(profile.router)
app.include_router(patient_assessments.router)
app.include_router(patients.router)
app.include_router(reminders.router)
app.include_router(clinician.router)
app.include_router(clinician_action_plans.router)
app.include_router(appointments.router)


@app.get("/")
def read_root() -> dict[str, str]:
    return {
        "service": "server-api",
        "status": "running",
        "docs": "/docs",
    }


@app.exception_handler(NotFoundError)
async def record_not_found(request: Request, error: Exception):
    return JSONResponse({"detail": str(error)}, status_code=404)
