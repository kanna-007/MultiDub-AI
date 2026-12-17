import logging
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from backend.config import FRONTEND_DIR, PRIVACY_STATEMENT
from backend.api.routes import router as api_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("video-dubbing")

app = FastAPI(
    title="MultiDub AI — Multilingual Video Dubbing Platform",
    description="Full-stack AI video dubbing pipeline with face verification, editable transcripts/translations, cross-language voice cloning with synthetic fallback, expression-preserving lip-sync, and dual comparison player.",
    version="2.0.0"
)

# Enable CORS for local testing & development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API endpoints
app.include_router(api_router)

# Mount frontend static directory
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

@app.get("/")
async def serve_index():
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"message": "Multilingual Video Dubbing API is running. Frontend index.html not found."}

@app.get("/health")
@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "Multilingual AI Video Dubbing",
        "privacy": PRIVACY_STATEMENT
    }
