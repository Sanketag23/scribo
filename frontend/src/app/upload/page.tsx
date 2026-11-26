'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://127.0.0.1:8000';

interface Stage { id: string; label: string }
interface Job {
  id: string;
  course_id: string;
  lecture_id: string;
  title: string;
  has_slides: boolean;
  stage: string;
  stage_label: string;
  status: 'queued' | 'running' | 'done' | 'error';
  error: string | null;
  detail: string | null;
  stages: Stage[];
}
interface UploadConfig { max_mb: number; max_minutes: number; media_extensions: string[]; uploads_enabled: boolean }

type Phase = 'form' | 'uploading' | 'processing' | 'done' | 'error';

function formatMB(bytes: number) {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function UploadPage() {
  const [config, setConfig] = useState<UploadConfig | null>(null);
  const [serverWaking, setServerWaking] = useState(true);
  const [media, setMedia] = useState<File | null>(null);
  const [slides, setSlides] = useState<File | null>(null);
  const [title, setTitle] = useState('');
  const [course, setCourse] = useState('uploads');
  const [phase, setPhase] = useState<Phase>('form');
  const [uploadPct, setUploadPct] = useState(0);
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const startedAt = useRef<number>(0);

  // Load limits (this also wakes the free-tier backend if it is asleep)
  useEffect(() => {
    let cancelled = false;
    fetch(`${API_URL}/upload/config`)
      .then(r => r.json())
      .then(c => { if (!cancelled) { setConfig(c); setServerWaking(false); } })
      .catch(() => { if (!cancelled) setServerWaking(false); });
    return () => { cancelled = true; };
  }, []);

  // Elapsed timer while working
  useEffect(() => {
    if (phase !== 'uploading' && phase !== 'processing') return;
    const t = setInterval(() => setElapsed(Math.round((Date.now() - startedAt.current) / 1000)), 1000);
    return () => clearInterval(t);
  }, [phase]);

  // Poll job status
  useEffect(() => {
    if (phase !== 'processing' || !job) return;
    const t = setInterval(async () => {
      try {
        const r = await fetch(`${API_URL}/jobs/${job.id}`);
        const j: Job = await r.json();
        if (!r.ok) throw new Error((j as unknown as { detail?: string }).detail || 'Lost track of the job');
        setJob(j);
        if (j.status === 'done') setPhase('done');
        if (j.status === 'error') { setError(j.error || 'Processing failed'); setPhase('error'); }
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Lost connection to the server');
        setPhase('error');
      }
    }, 3000);
    return () => clearInterval(t);
  }, [phase, job]);

  const onMediaChange = (f: File | null) => {
    setMedia(f);
    if (f && !title) setTitle(f.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').slice(0, 80));
  };

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!media) { setError('Choose a lecture recording first.'); return; }
    if (config && media.size > config.max_mb * 1024 * 1024) {
      setError(`That file is ${formatMB(media.size)}; the demo limit is ${config.max_mb} MB.`);
      return;
    }

    const form = new FormData();
    form.append('file', media);
    if (slides) form.append('slides', slides);
    form.append('title', title.trim() || media.name);
    form.append('course', course.trim() || 'uploads');

    // XHR (not fetch) so we can show real upload progress
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_URL}/upload`);
    xhr.upload.onprogress = ev => { if (ev.lengthComputable) setUploadPct(Math.round((ev.loaded / ev.total) * 100)); };
    xhr.onload = () => {
      let body: Job & { detail?: string };
      try { body = JSON.parse(xhr.responseText); } catch { body = { detail: xhr.responseText } as Job & { detail?: string }; }
      if (xhr.status >= 200 && xhr.status < 300) {
        setJob(body);
        setPhase('processing');
      } else {
        setError(typeof body.detail === 'string' ? body.detail : `Upload failed (HTTP ${xhr.status})`);
        setPhase('error');
      }
    };
    xhr.onerror = () => { setError('Network error while uploading. Please try again.'); setPhase('error'); };
    startedAt.current = Date.now();
    setElapsed(0);
    setUploadPct(0);
    setPhase('uploading');
    xhr.send(form);
  };

  const reset = () => { setPhase('form'); setJob(null); setError(null); setUploadPct(0); };

  const stages = (job?.stages || []).filter(s => s.id !== 'queued' && (s.id !== 'reading_slides' || job?.has_slides));
  const currentIdx = job ? stages.findIndex(s => s.id === job.stage) : -1;

  return (
    <main className="page-narrow">
      <Link href="/" className="back-link">← Back to Courses</Link>

      <div style={{ marginBottom: '2rem' }}>
        <span className="eyebrow">Try the pipeline</span>
        <h1 className="page-title">Upload a lecture</h1>
        <p style={{ color: 'var(--text-muted)', lineHeight: 1.6, marginTop: '0.75rem' }}>
          Upload a lecture recording (audio or video) and, optionally, its slide deck. Scribo transcribes the audio with
          Gemini, fuses it with the slide text into structured notes, and indexes everything for the grounded RAG
          study assistant.
        </p>
      </div>

      {phase === 'form' && (
        <form onSubmit={submit} className="glass-panel upload-card">
          <label className="field">
            <span className="field-label">Lecture recording <em>required</em></span>
            <input
              type="file"
              accept={config?.media_extensions.join(',') || 'audio/*,video/*'}
              onChange={e => onMediaChange(e.target.files?.[0] || null)}
            />
            <span className="field-hint">
              Audio or video ({(config?.media_extensions || ['.mp3', '.mp4', '.m4a', '.wav']).join(', ')}).
              {config && ` Up to ${config.max_mb} MB and ${config.max_minutes} minutes.`}
              {media && <> Selected: <strong>{media.name}</strong> ({formatMB(media.size)})</>}
            </span>
          </label>

          <label className="field">
            <span className="field-label">Slide deck <em>optional</em></span>
            <input type="file" accept=".pdf,application/pdf" onChange={e => setSlides(e.target.files?.[0] || null)} />
            <span className="field-hint">PDF with selectable text. Slides are fused into the notes and indexed for search.</span>
          </label>

          <div className="field-row">
            <label className="field">
              <span className="field-label">Lecture title</span>
              <input className="text-input" value={title} onChange={e => setTitle(e.target.value)} placeholder="e.g. Intro to Transformers" maxLength={120} />
            </label>
            <label className="field">
              <span className="field-label">Course</span>
              <input className="text-input" value={course} onChange={e => setCourse(e.target.value)} placeholder="uploads" maxLength={24} />
            </label>
          </div>

          {error && <p className="error-text">{error}</p>}
          {config && !config.uploads_enabled && <p className="error-text">Uploads are currently disabled on the server.</p>}

          <button type="submit" className="primary-btn" disabled={!media || (config ? !config.uploads_enabled : false)}>
            Process lecture
          </button>
          <p className="field-hint" style={{ textAlign: 'center' }}>
            {serverWaking
              ? 'Waking up the demo server (free tier, can take ~1 minute)…'
              : 'Typically 1–3 minutes for a 20-minute lecture. Demo uploads are temporary and may be cleared when the free server restarts.'}
          </p>
        </form>
      )}

      {(phase === 'uploading' || phase === 'processing' || phase === 'done') && (
        <div className="glass-panel upload-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: '1rem', flexWrap: 'wrap' }}>
            <h2 style={{ fontSize: '1.25rem', color: '#fff' }}>{job?.title || title || media?.name}</h2>
            <span className="field-hint">{elapsed}s elapsed</span>
          </div>

          <ol className="stage-list">
            <li className={phase === 'uploading' ? 'stage active' : 'stage complete'}>
              <span className="stage-dot" />
              <span>Uploading {phase === 'uploading' && `(${uploadPct}%)`}</span>
            </li>
            {stages.map((s, i) => {
              const state = phase === 'done' || (currentIdx >= 0 && i < currentIdx) ? 'complete'
                : i === currentIdx && phase === 'processing' ? 'active' : '';
              return (
                <li key={s.id} className={`stage ${state}`}>
                  <span className="stage-dot" />
                  <span>{s.label}</span>
                </li>
              );
            })}
          </ol>

          {phase === 'uploading' && (
            <div className="progress"><div className="progress-bar" style={{ width: `${uploadPct}%` }} /></div>
          )}
          {job?.detail && <p className="field-hint">{job.detail}</p>}

          {phase === 'done' && job && (
            <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap', marginTop: '0.5rem' }}>
              <Link href={`/courses/${job.course_id}/${job.lecture_id}`} className="primary-btn" style={{ textDecoration: 'none' }}>
                Open notes & ask questions →
              </Link>
              <button className="secondary-btn" onClick={reset}>Upload another</button>
            </div>
          )}
        </div>
      )}

      {phase === 'error' && (
        <div className="glass-panel upload-card">
          <h2 style={{ fontSize: '1.2rem', color: '#fca5a5' }}>Something went wrong</h2>
          <p style={{ color: 'var(--text-muted)', lineHeight: 1.6 }}>{error}</p>
          <button className="secondary-btn" onClick={reset}>Try again</button>
        </div>
      )}
    </main>
  );
}
