import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlparse

import cv2
import numpy as np
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl

BASE = Path(__file__).resolve().parent
DATA = Path(os.getenv("DATA_DIR", str(BASE / "data"))).resolve()
DATA.mkdir(parents=True, exist_ok=True)
MAX_VIDEO_BYTES = 250 * 1024 * 1024
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_DURATION = 180
JOB_RE = re.compile(r"^[a-f0-9]{12}$")

app = FastAPI(title="JJ Template Studio API", version="1.0.0")

origins = [x.strip() for x in os.getenv("FRONTEND_ORIGINS", "*").split(",") if x.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)
app.mount("/files", StaticFiles(directory=str(DATA)), name="files")


class LinkRequest(BaseModel):
    url: HttpUrl


def run(cmd, timeout=240):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Program {cmd[0]} belum terpasang di server.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Proses melewati batas waktu server.") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout or "Proses gagal")[-1800:]
        raise RuntimeError(detail)
    return result.stdout.strip()


def ensure_job(job: str) -> Path:
    if not JOB_RE.fullmatch(job):
        raise HTTPException(400, "ID project tidak valid.")
    folder = (DATA / job).resolve()
    if folder.parent != DATA or not folder.is_dir():
        raise HTTPException(404, "Project tidak ditemukan atau sudah tidak tersedia.")
    return folder


def valid_tiktok(raw: str) -> bool:
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower()
        return parsed.scheme == "https" and (
            host == "tiktok.com" or host.endswith(".tiktok.com") or
            host == "tiktokv.com" or host.endswith(".tiktokv.com")
        )
    except Exception:
        return False


def probe_duration(path: Path) -> float:
    value = run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path)
    ], timeout=30)
    return float(value)


def analyze_video(path: Path, job: str):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError("Video tidak dapat dibaca oleh OpenCV.")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    duration = total_frames / fps if total_frames else probe_duration(path)
    if duration <= 0 or duration > MAX_DURATION:
        cap.release()
        raise RuntimeError(f"Durasi video harus antara 1 sampai {MAX_DURATION} detik.")
    sample_step = max(1, round(fps / 5))
    cuts = [0.0]
    previous = None
    frame_index = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if frame_index % sample_step == 0:
            small = cv2.resize(frame, (96, 54))
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [24, 16], [0, 180, 0, 256])
            cv2.normalize(hist, hist)
            if previous is not None:
                distance = cv2.compareHist(previous, hist, cv2.HISTCMP_BHATTACHARYYA)
                timestamp = frame_index / fps
                if distance > 0.48 and timestamp - cuts[-1] >= 0.55:
                    cuts.append(timestamp)
            previous = hist
        frame_index += 1
    cap.release()
    cuts.append(duration)

    merged = [cuts[0]]
    for timestamp in cuts[1:-1]:
        if timestamp - merged[-1] >= 0.65:
            merged.append(timestamp)
    merged.append(duration)
    if len(merged) > 25:
        indices = np.linspace(0, len(merged) - 1, 25).round().astype(int)
        merged = [merged[i] for i in indices]
        merged[-1] = duration

    slots = []
    folder = DATA / job
    for index, (start, end) in enumerate(zip(merged, merged[1:])):
        thumb = folder / f"slot_{index}.jpg"
        run([
            "ffmpeg", "-y", "-ss", str((start + end) / 2), "-i", str(path),
            "-frames:v", "1", "-q:v", "4", str(thumb)
        ], timeout=45)
        slots.append({
            "index": index, "start": round(start, 3), "end": round(end, 3),
            "duration": round(end - start, 3),
            "thumbnail": f"/files/{job}/{thumb.name}"
        })
    return {"duration": round(duration, 3), "slots": slots}


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "service": "JJ Template Studio API",
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "ffprobe": shutil.which("ffprobe") is not None,
    }


@app.post("/api/import")
def import_video(body: LinkRequest):
    url = str(body.url)
    if not valid_tiktok(url):
        raise HTTPException(400, "Gunakan URL HTTPS TikTok yang valid.")
    job = uuid.uuid4().hex[:12]
    folder = DATA / job
    folder.mkdir(parents=True, exist_ok=False)
    try:
        # Hanya mengambil video publik yang dapat diakses secara normal.
        run([
            "yt-dlp", "--no-playlist", "--no-warnings", "--socket-timeout", "20",
            "--retries", "1", "--max-filesize", str(MAX_VIDEO_BYTES),
            "-f", "bv*+ba/b", "--merge-output-format", "mp4",
            "-o", str(folder / "source.%(ext)s"), url
        ], timeout=240)
        candidates = [p for p in folder.glob("source.*") if p.is_file()]
        if not candidates:
            raise RuntimeError("Tidak ada file video yang berhasil diambil dari link tersebut.")
        video = candidates[0]
        if video.stat().st_size > MAX_VIDEO_BYTES:
            raise RuntimeError("Ukuran video melebihi batas 250 MB.")
        analysis = analyze_video(video, job)
        (folder / "project.json").write_text(json.dumps(analysis, indent=2), encoding="utf-8")
        return {"job": job, "source_video": f"/files/{job}/{video.name}", **analysis}
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(
            422,
            "Video tidak berhasil diproses. Pastikan video publik dan dapat diakses. "
            "TikTok dapat membatasi akses otomatis; aplikasi tidak melewati login atau pembatasan. "
            f"Detail: {str(exc)[:500]}"
        ) from exc


@app.post("/api/{job}/photo/{slot}")
async def replace_photo(job: str, slot: int, file: UploadFile = File(...)):
    folder = ensure_job(job)
    project_file = folder / "project.json"
    if not project_file.exists():
        raise HTTPException(404, "Data project tidak ditemukan.")
    project = json.loads(project_file.read_text(encoding="utf-8"))
    if slot < 0 or slot >= len(project["slots"]):
        raise HTTPException(404, "Slot foto tidak ditemukan.")
    if file.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(400, "File harus JPG, PNG, atau WEBP.")
    raw = await file.read()
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise HTTPException(400, "Foto kosong atau melebihi batas 12 MB.")
    image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(400, "File gambar tidak valid.")
    destination = folder / f"replacement_{slot}.jpg"
    if not cv2.imwrite(str(destination), image, [int(cv2.IMWRITE_JPEG_QUALITY), 94]):
        raise HTTPException(500, "Gagal menyimpan foto pengganti.")
    return {"ok": True, "replacement": f"/files/{job}/{destination.name}"}


@app.post("/api/{job}/render")
def render(job: str):
    folder = ensure_job(job)
    project_file = folder / "project.json"
    if not project_file.exists():
        raise HTTPException(404, "Project tidak ditemukan.")
    project = json.loads(project_file.read_text(encoding="utf-8"))
    slots = project.get("slots", [])
    if not slots:
        raise HTTPException(400, "Tidak ada slot yang dapat dirender.")
    output = folder / "hasil.mp4"
    inputs = []
    filters = []
    for index, slot in enumerate(slots):
        replacement = folder / f"replacement_{index}.jpg"
        source_image = replacement if replacement.exists() else folder / f"slot_{index}.jpg"
        if not source_image.exists():
            raise HTTPException(500, f"Thumbnail slot {index + 1} tidak ditemukan.")
        inputs += ["-loop", "1", "-t", str(max(0.2, float(slot["duration"]))), "-i", str(source_image)]
        filters.append(
            f"[{index}:v]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,setsar=1,fps=30,format=yuv420p[v{index}]"
        )
    joined = "".join(f"[v{i}]" for i in range(len(slots)))
    filters.append(f"{joined}concat=n={len(slots)}:v=1:a=0[outv]")
    try:
        source_candidates = [p for p in folder.glob("source.*") if p.is_file()]
        if not source_candidates:
            raise RuntimeError("Video referensi tidak ditemukan.")
        source_video = source_candidates[0]
        audio_input_index = len(slots)
        run([
            "ffmpeg", "-y", *inputs, "-i", str(source_video),
            "-filter_complex", ";".join(filters),
            "-map", "[outv]", "-map", f"{audio_input_index}:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-c:a", "aac", "-b:a", "128k", "-shortest",
            "-movflags", "+faststart", str(output)
        ], timeout=240)
    except Exception as exc:
        raise HTTPException(500, f"Render gagal: {str(exc)[:500]}") from exc
    return {"ok": True, "video": f"/files/{job}/hasil.mp4"}


@app.get("/")
def root():
    return {"message": "JJ Template Studio API", "health": "/api/health"}
