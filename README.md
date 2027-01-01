# JJ Template Studio

Aplikasi ini memiliki dua komponen:
- Frontend statis: GitHub Pages (index.html, style.css, app.js).
- Backend API: Python FastAPI + yt-dlp + OpenCV + FFmpeg.

## Struktur repository

Semua file aplikasi berada di root repository agar cocok dengan GitHub Pages root dan Dockerfile.

## Deploy frontend ke GitHub Pages

1. Commit `index.html`, `style.css`, dan `app.js` ke branch `main`.
2. Buka Settings > Pages.
3. Pilih Deploy from a branch, branch `main`, folder `/ (root)`, lalu Save.
4. Tunggu GitHub Pages selesai menerbitkan situs.

## Deploy backend

Backend tidak berjalan di GitHub Pages. Deploy repository yang sama sebagai Docker Web Service pada penyedia hosting yang mendukung Docker, Python, FFmpeg, dan persistent disk.

Konfigurasi `render.yaml` disediakan sebagai contoh konfigurasi Render Blueprint:
- Dockerfile: `./Dockerfile`
- Health check: `/api/health`
- Persistent data directory: `/var/data`
- `FRONTEND_ORIGINS`: untuk uji awal `*`; untuk penggunaan publik sebaiknya diganti dengan origin GitHub Pages yang tepat, misalnya `https://USERNAME.github.io`.

Setelah deploy, buka `https://ALAMAT-BACKEND/api/health`. Pastikan JSON menunjukkan `"ok": true`, `"ffmpeg": true`, dan `"ffprobe": true`.

## Hubungkan frontend ke backend

1. Buka situs GitHub Pages.
2. Pada kolom **Alamat backend server**, masukkan URL HTTPS backend saja, tanpa `/api/health`.
3. Tekan **Simpan**. Harus muncul status `Backend terhubung`.
4. Tempel URL video TikTok publik yang boleh kamu olah, lalu tekan **Buat template**.
5. Ganti foto slot dan tekan **Render video**.

Alamat backend disimpan di localStorage browser perangkat tersebut.

## Jalankan backend lokal

Membutuhkan Python 3.11, FFmpeg, dan ffprobe.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

## Batasan penting

- TikTok dapat membatasi pengambilan otomatis. Video privat, dihapus, dibatasi wilayah/umur, atau memerlukan login tidak dapat diproses. Aplikasi tidak melewati login, DRM, atau kontrol akses.
- Analisis mendeteksi perubahan visual dan hanya memperkirakan slot foto.
- Hasil render MVP menyusun foto pengganti dengan durasi slot. Ini bukan salinan proyek asli, efek, keyframe, transisi, atau audio TikTok.
- Hosting harus mendukung proses yt-dlp/FFmpeg dan penyimpanan yang cukup. Gunakan persistent disk karena filesystem hosting sementara dapat terhapus saat restart/deploy.
- Batasi akses dan penggunaan sebelum membuka layanan ke publik.


## Editor preview and timeline
The editor shows the reference video in a playable video player. Scene thumbnail buttons seek the player to each detected scene. Replacing a photo updates the selected media slot. Export assembles the replacement stills for their detected durations and attempts to retain the reference audio. It does not reconstruct the original effects or transitions.
