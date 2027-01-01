import os, re, uuid, json, shutil, subprocess
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import cv2

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
DATA.mkdir(exist_ok=True)
app = FastAPI(title="JJ Template Studio API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/files", StaticFiles(directory=DATA), name="files")

class LinkRequest(BaseModel):
    url: str

def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout)[-2500:])
    return p.stdout

def valid_tiktok(url):
    try:
        u = urlparse(url)
        return u.scheme in ("http", "https") and (u.hostname or "").lower().endswith(("tiktok.com", "tiktokv.com"))
    except Exception:
        return False

def probe_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)])
    return max(0.1, float(out.strip()))

def analyze(path, job):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError("Video tidak dapat dibaca.")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    duration = total / fps if total else probe_duration(path)
    # Detect cuts by comparing downscaled HSV histograms at 8 fps.
    sample_step = max(1, round(fps / 8))
    cuts = [0.0]
    prev = None
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok: break
        if idx % sample_step == 0:
            small = cv2.resize(frame, (96, 54))
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0,1], None, [24,16], [0,180,0,256])
            cv2.normalize(hist, hist)
            if prev is not None:
                d = cv2.compareHist(prev, hist, cv2.HISTCMP_BHATTACHARYYA)
                t = idx / fps
                if d > 0.48 and t - cuts[-1] >= 0.35:
                    cuts.append(t)
            prev = hist
        idx += 1
    cap.release()
    cuts.append(duration)
    # Merge very short fragments and cap slots for browser usability.
    merged = [cuts[0]]
    for t in cuts[1:-1]:
        if t - merged[-1] >= 0.55:
            merged.append(t)
    merged.append(duration)
    if len(merged) > 25:
        stride = (len(merged)-1)/24
        merged = [merged[round(i*stride)] for i in range(25)]
        merged[-1] = duration
    slots=[]
    for i,(a,b) in enumerate(zip(merged, merged[1:])):
        thumb = DATA/job/f"slot_{i}.jpg"
        run(["ffmpeg","-y","-ss",str((a+b)/2),"-i",str(path),"-frames:v","1","-q:v","3",str(thumb)])
        slots.append({"index":i,"start":round(a,3),"end":round(b,3),"duration":round(b-a,3),"thumbnail":f"/files/{job}/slot_{i}.jpg","replacement":None})
    return {"duration":round(duration,3),"slots":slots}

@app.get("/api/health")
def health():
    return {"ok":True,"service":"JJ Template Studio","note":"Needs FFmpeg and yt-dlp installed."}

@app.post("/api/import")
def import_tiktok(body: LinkRequest):
    if not valid_tiktok(body.url):
        raise HTTPException(400,"Masukkan URL TikTok yang valid.")
    job = uuid.uuid4().hex[:12]
    folder = DATA/job
    folder.mkdir()
    video = folder/"source.mp4"
    try:
        # Uses yt-dlp for publicly accessible videos; no login/cookie or access-control bypass.
        run(["yt-dlp","--no-playlist","--no-warnings","-f","bv*+ba/b","--merge-output-format","mp4","-o",str(video),body.url])
        if not video.exists():
            candidates=list(folder.glob("source.*"))
            if not candidates: raise RuntimeError("TikTok tidak mengembalikan file video yang dapat diakses.")
            video=candidates[0]
        analysis=analyze(video,job)
        (folder/"project.json").write_text(json.dumps(analysis,indent=2),encoding="utf-8")
        return {"job":job,"video":f"/files/{job}/{video.name}",**analysis}
    except Exception as e:
        shutil.rmtree(folder,ignore_errors=True)
        raise HTTPException(422,"Tidak berhasil mengambil/menganalisis video. Link mungkin privat, dibatasi, dihapus, atau tidak didukung. Detail: "+str(e)[:700])

@app.post("/api/{job}/photo/{slot}")
async def upload_photo(job: str, slot: int, file: UploadFile=File(...)):
    folder=DATA/job
    if not folder.exists(): raise HTTPException(404,"Project tidak ditemukan.")
    ext=Path(file.filename or "").suffix.lower()
    if ext not in (".jpg",".jpeg",".png",".webp"): raise HTTPException(400,"Gunakan JPG, PNG, atau WEBP.")
    dest=folder/f"replacement_{slot}.jpg"
    raw=folder/f"upload_{slot}{ext}"
    raw.write_bytes(await file.read())
    img=cv2.imread(str(raw))
    if img is None: raw.unlink(missing_ok=True); raise HTTPException(400,"File gambar tidak valid.")
    h,w=img.shape[:2]
    # Normalize orientation/size while preserving crop-to-fill behavior at render time.
    cv2.imwrite(str(dest),img,[int(cv2.IMWRITE_JPEG_QUALITY),94])
    raw.unlink(missing_ok=True)
    project=json.loads((folder/"project.json").read_text())
    if slot<0 or slot>=len(project["slots"]): raise HTTPException(404,"Slot tidak ditemukan.")
    project["slots"][slot]["replacement"]=f"/files/{job}/{dest.name}"
    (folder/"project.json").write_text(json.dumps(project,indent=2))
    return {"ok":True,"replacement":project["slots"][slot]["replacement"]}

@app.post("/api/{job}/render")
def render(job: str):
    folder=DATA/job
    pf=folder/"project.json"
    if not pf.exists(): raise HTTPException(404,"Project tidak ditemukan.")
    project=json.loads(pf.read_text())
    out=folder/"hasil.mp4"
    inputs=[]; filters=[]
    for i,s in enumerate(project["slots"]):
        img=folder/f"replacement_{i}.jpg"
        if not img.exists():
            # Fallback to the original representative frame for slots not replaced.
            img=folder/f"slot_{i}.jpg"
        inputs += ["-loop","1","-t",str(max(.2,s["duration"])),"-i",str(img)]
        filters.append(f"[{i}:v]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p[v{i}]")
    concat="".join(f"[v{i}]" for i in range(len(filters)))
    filters.append(f"{concat}concat=n={len(filters)}:v=1:a=0[outv]")
    try:
        run(["ffmpeg","-y",*inputs,"-filter_complex",";".join(filters),"-map","[outv]","-c:v","libx264","-preset","veryfast","-crf","20","-movflags","+faststart",str(out)])
    except Exception as e:
        raise HTTPException(500,"Render gagal: "+str(e)[:600])
    return {"ok":True,"video":f"/files/{job}/hasil.mp4"}

@app.get("/")
def root():
    return {"message":"JJ Template Studio API","frontend":"Open ../frontend/index.html"}
