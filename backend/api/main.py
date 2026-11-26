from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import json
import os
import shutil
import tempfile

from scribo.config import settings

app = FastAPI(title="Scribo API")

# Comma-separated list of allowed frontend origins, e.g. "https://scribo.vercel.app"
_allowed_origins = [
    o.strip()
    for o in os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    # Also allow Vercel preview/production URLs for this project
    allow_origin_regex=os.getenv("ALLOWED_ORIGIN_REGEX", r"https://.*\.vercel\.app"),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/courses")
def list_courses():
    courses = []
    if not settings.COURSES_DATA_DIR.exists():
        return courses
    for course_dir in settings.COURSES_DATA_DIR.iterdir():
        # Only real courses (folders containing lecture notes), not chroma_db / caches
        if course_dir.is_dir() and not course_dir.name.startswith(".") and any(course_dir.glob("lecture_*.md")):
            courses.append(course_dir.name)
    return {"courses": courses}

@app.get("/courses/{course_id}")
def get_course_lectures(course_id: str):
    course_path = settings.COURSES_DATA_DIR / course_id
    if not course_path.exists():
        raise HTTPException(status_code=404, detail="Course not found")
    
    lectures = []
    titles = {}
    for file in sorted(course_path.glob("lecture_*.md")):
        lecture_id = file.stem.replace("lecture_", "")
        lectures.append(lecture_id)
        meta_path = course_path / f"lecture_{lecture_id}_meta.json"
        try:
            titles[lecture_id] = json.loads(meta_path.read_text(encoding="utf-8")).get("lecture_title")
        except Exception:
            pass
    return {"course": course_id, "lectures": lectures, "titles": titles}

@app.get("/courses/{course_id}/lectures/{lecture_id}")
def get_lecture_details(course_id: str, lecture_id: str):
    course_path = settings.COURSES_DATA_DIR / course_id
    md_path = course_path / f"lecture_{lecture_id}.md"
    json_path = course_path / f"lecture_{lecture_id}_transcript.json"
    
    if not md_path.exists():
        raise HTTPException(status_code=404, detail="Lecture not found")
        
    markdown_content = md_path.read_text(encoding="utf-8")
    
    transcript_segments = []
    if json_path.exists():
        try:
            transcript_segments = json.loads(json_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
            
    title = None
    meta_path = course_path / f"lecture_{lecture_id}_meta.json"
    if meta_path.exists():
        try:
            title = json.loads(meta_path.read_text(encoding="utf-8")).get("lecture_title")
        except json.JSONDecodeError:
            pass

    return {
        "course": course_id,
        "lecture": lecture_id,
        "title": title,
        "markdown": markdown_content,
        "segments": transcript_segments
    }

class QueryRequest(BaseModel):
    query: str
    course_id: str | None = None
    query_rewriting: bool = True
    history: list[dict] | None = None

_engine = None


def get_engine():
    """Build the QueryEngine once and reuse it (loading ChromaDB + reranker per request is slow and memory-hungry)."""
    global _engine
    if _engine is None:
        from scribo.rag.query_engine import QueryEngine
        _engine = QueryEngine()
    return _engine


@app.post("/query")
def query_rag(request: QueryRequest):
    try:
        engine = get_engine()
        return engine.query(
            question=request.query,
            course_id=request.course_id,
            enable_query_rewriting=request.query_rewriting,
            history=request.history
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ---------------------------------------------------------------------------------------
# Web uploads: lecture recording (+ optional slides) -> background ingestion job
# ---------------------------------------------------------------------------------------
UPLOAD_MAX_MB = int(os.getenv("UPLOAD_MAX_MB", "150"))
UPLOAD_MAX_MINUTES = float(os.getenv("UPLOAD_MAX_MINUTES", "45"))
UPLOAD_MAX_PER_DAY = int(os.getenv("UPLOAD_MAX_PER_DAY", "25"))
MEDIA_EXTENSIONS = {".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".webm", ".mp4", ".mov", ".mkv", ".m4v"}

_jobs = None


def get_jobs():
    global _jobs
    if _jobs is None:
        from scribo.jobs import JobManager
        _jobs = JobManager(get_vector_store=lambda: get_engine().vector_store)
    return _jobs


async def _save_upload(upload: UploadFile, dest: Path, max_bytes: int) -> int:
    size = 0
    with dest.open("wb") as out:
        while chunk := await upload.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                raise HTTPException(status_code=413, detail=f"File is larger than {max_bytes // (1024 * 1024)} MB.")
            out.write(chunk)
    return size


@app.get("/upload/config")
def upload_config():
    return {
        "max_mb": UPLOAD_MAX_MB,
        "max_minutes": UPLOAD_MAX_MINUTES,
        "media_extensions": sorted(MEDIA_EXTENSIONS),
        "uploads_enabled": settings.validate_gemini_key(),
    }


@app.post("/upload", status_code=202)
async def upload_lecture(
    file: UploadFile = File(..., description="Lecture recording (audio or video)"),
    slides: UploadFile | None = File(None, description="Optional slide deck (PDF)"),
    title: str = Form(...),
    course: str = Form("uploads"),
):
    from scribo.jobs import slugify, probe_duration_seconds

    if not settings.validate_gemini_key():
        raise HTTPException(status_code=503, detail="Uploads are disabled: no Gemini API key configured on the server.")
    title = title.strip()[:120]
    if not title:
        raise HTTPException(status_code=400, detail="Please give the lecture a title.")
    course_id = slugify(course or "uploads", 24)

    ext = Path(file.filename or "").suffix.lower()
    if ext not in MEDIA_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported recording type '{ext or '?'}'. Use one of: {', '.join(sorted(MEDIA_EXTENSIONS))}")
    if slides is not None and slides.filename and Path(slides.filename).suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Slides must be a PDF.")

    jobs = get_jobs()
    if jobs.jobs_since(24 * 3600) >= UPLOAD_MAX_PER_DAY:
        raise HTTPException(status_code=429, detail="The daily demo upload limit has been reached. Please try again tomorrow.")
    if jobs.active_count() >= 3:
        raise HTTPException(status_code=429, detail="A few lectures are already processing. Please try again in a couple of minutes.")

    work_dir = Path(tempfile.mkdtemp(prefix="upload_", dir=settings.TEMP_STORAGE_DIR))
    try:
        media_path = work_dir / f"recording{ext}"
        await _save_upload(file, media_path, UPLOAD_MAX_MB * 1024 * 1024)

        duration = probe_duration_seconds(media_path)
        if duration is None:
            raise HTTPException(status_code=400, detail="Could not read this recording. Is it a valid audio/video file?")
        if duration > UPLOAD_MAX_MINUTES * 60:
            raise HTTPException(status_code=400, detail=f"Recording is {duration / 60:.0f} min long; the demo limit is {UPLOAD_MAX_MINUTES:.0f} min.")

        slides_path = None
        if slides is not None and slides.filename:
            slides_path = work_dir / "slides.pdf"
            await _save_upload(slides, slides_path, 30 * 1024 * 1024)
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise

    job = jobs.submit(course_id=course_id, title=title, media_path=media_path, slides_path=slides_path)
    return job.to_dict()


@app.get("/jobs/{job_id}")
def job_status(job_id: str):
    job = get_jobs().get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found (the demo server may have restarted).")
    return job.to_dict()
