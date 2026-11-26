"""Background ingestion jobs for web uploads.

An upload (lecture audio/video + optional slide PDF) runs through the same pipeline as
``scribo process``: extract audio -> Gemini STT -> slide text extraction -> note synthesis
(fused with slides) -> persist -> index notes + slides into the hybrid RAG store.

Jobs run one at a time in a worker thread (the free hosting tier has little RAM/CPU),
and their state lives in memory, so it is meant for demos rather than production.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Optional

from scribo.config import settings

STAGES = [
    ("queued", "Waiting in queue"),
    ("extracting_audio", "Extracting & compressing audio"),
    ("transcribing", "Transcribing speech with Gemini"),
    ("reading_slides", "Extracting slide text"),
    ("synthesizing", "Synthesizing structured notes"),
    ("indexing", "Embedding & indexing for RAG"),
    ("done", "Done"),
]
STAGE_LABELS = dict(STAGES)


@dataclass
class Job:
    id: str
    course_id: str
    lecture_id: str
    title: str
    has_slides: bool
    stage: str = "queued"
    status: str = "queued"  # queued | running | done | error
    error: Optional[str] = None
    detail: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["stage_label"] = STAGE_LABELS.get(self.stage, self.stage)
        d["stages"] = [{"id": s, "label": label} for s, label in STAGES]
        return d


def slugify(text: str, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug[:max_len].strip("_") or "lecture"


def probe_duration_seconds(path: Path) -> Optional[float]:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        return float(out.stdout.strip())
    except Exception:
        return None


def extract_audio(src: Path, dst: Path) -> None:
    """Convert any audio/video file to mono 16 kHz 48 kbps MP3 (small upload for STT)."""
    proc = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k", str(dst)],
        capture_output=True, text=True, timeout=900,
    )
    if proc.returncode != 0 or not dst.exists():
        raise RuntimeError(f"Could not read audio from the uploaded file: {proc.stderr.strip()[:300]}")


class JobManager:
    def __init__(self, get_vector_store: Callable):
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._queue: list[tuple[str, Path, Optional[Path]]] = []
        self._cond = threading.Condition(self._lock)
        self._get_vector_store = get_vector_store
        self._worker = threading.Thread(target=self._run_forever, daemon=True)
        self._worker.start()

    # ---- public API -------------------------------------------------------------------
    def submit(self, course_id: str, title: str, media_path: Path, slides_path: Optional[Path]) -> Job:
        job_id = uuid.uuid4().hex[:10]
        lecture_id = f"{slugify(title, 32)}_{job_id[:4]}"
        job = Job(id=job_id, course_id=course_id, lecture_id=lecture_id, title=title, has_slides=slides_path is not None)
        with self._cond:
            self._jobs[job_id] = job
            self._queue.append((job_id, media_path, slides_path))
            self._cond.notify()
        return job

    def get(self, job_id: str) -> Optional[Job]:
        return self._jobs.get(job_id)

    def active_count(self) -> int:
        return sum(1 for j in self._jobs.values() if j.status in ("queued", "running"))

    def jobs_since(self, seconds: float) -> int:
        cutoff = time.time() - seconds
        return sum(1 for j in self._jobs.values() if j.created_at >= cutoff)

    # ---- worker ---------------------------------------------------------------------
    def _run_forever(self) -> None:
        while True:
            with self._cond:
                while not self._queue:
                    self._cond.wait()
                job_id, media_path, slides_path = self._queue.pop(0)
            job = self._jobs[job_id]
            try:
                job.status = "running"
                self._process(job, media_path, slides_path)
                job.stage, job.status = "done", "done"
            except Exception as e:  # surface a readable error to the UI
                job.status = "error"
                job.error = str(e)[:500]
            finally:
                job.finished_at = time.time()
                shutil.rmtree(media_path.parent, ignore_errors=True)

    def _process(self, job: Job, media_path: Path, slides_path: Optional[Path]) -> None:
        from scribo.pipeline.audio.transcriber import AudioTranscriber
        from scribo.pipeline.slides.extractor import extract_pdf_text
        from scribo.pipeline.synthesis.synthesizer import NoteSynthesizer
        from scribo.rag.chunker import split_markdown_by_headers, split_slides_by_page
        from scribo.storage.local_store import save_lecture, save_slides_text

        work_dir = media_path.parent

        job.stage = "extracting_audio"
        audio_path = work_dir / "audio.mp3"
        extract_audio(media_path, audio_path)
        duration = probe_duration_seconds(audio_path)

        job.stage = "transcribing"
        transcript = AudioTranscriber(provider="gemini").transcribe(audio_path)
        if not transcript.formatted_text.strip():
            raise RuntimeError("No speech could be transcribed from this recording.")
        job.detail = f"{len(transcript.raw_text.split())} words transcribed"

        slides_text = None
        if slides_path is not None:
            job.stage = "reading_slides"
            slides_text = extract_pdf_text(str(slides_path))
            if not slides_text.strip():
                job.detail = "Slides had no extractable text (scanned PDF?) — continuing with audio only"
                slides_text = None

        job.stage = "synthesizing"
        notes = NoteSynthesizer().synthesize_from_transcript(
            transcript=transcript.formatted_text,
            lecture_title=job.title,
            course_id=job.course_id,
            slides_text=slides_text,
        )
        if not notes.strip():
            raise RuntimeError("Note synthesis returned an empty result.")

        save_lecture(
            course_id=job.course_id,
            lecture_id=job.lecture_id,
            title=job.title,
            notes_content=notes,
            transcript_content=transcript.formatted_text,
            transcript_segments=[s.model_dump() for s in transcript.segments],
            audio_meta={"duration_seconds": duration, "source": "web upload"},
            synthesis_model=settings.DEFAULT_MODEL,
            stt_provider="gemini",
            extra={"uploaded_via": "web", "has_slides": slides_text is not None},
        )
        if slides_text:
            save_slides_text(job.course_id, job.lecture_id, slides_text)

        job.stage = "indexing"
        store = self._get_vector_store()
        store.add_chunks(split_markdown_by_headers(notes, job.course_id, job.lecture_id))
        if slides_text:
            store.add_chunks(split_slides_by_page(slides_text, job.course_id, job.lecture_id), id_prefix="slide_")
