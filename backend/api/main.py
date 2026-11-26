from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
import json
import os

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
    for file in course_path.glob("lecture_*.md"):
        lecture_id = file.stem.replace("lecture_", "")
        lectures.append(lecture_id)
    return {"course": course_id, "lectures": lectures}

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
            
    return {
        "course": course_id,
        "lecture": lecture_id,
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
