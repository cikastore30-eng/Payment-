# JJ Template Studio (MVP backend + frontend)

## Yang sudah disediakan
- Frontend web terpisah dari backend API.
- Input URL TikTok publik melalui backend `yt-dlp` (tidak meminta pengguna download/upload video).
- Analisis pergantian adegan berbasis perbedaan histogram OpenCV, lalu membuat thumbnail dan slot.
- Upload foto pengganti per slot.
- Render MP4 vertikal 1080x1920 dengan FFmpeg.

## Batasan yang perlu dipahami
- Ini MVP yang bisa dijalankan sendiri, bukan layanan cloud yang sudah di-host.
- TikTok dapat membatasi pengambilan video. Video privat, dihapus, dibatasi wilayah/umur, atau memerlukan login tidak akan bisa diambil. Aplikasi tidak mencoba melewati login, DRM, atau kontrol akses.
- Deteksi slot adalah perkiraan dari perubahan visual. Sistem tidak dapat mengetahui efek, keyframe, font, transisi, atau proyek asli secara sempurna hanya dari video hasil akhir.
- Render MVP menyusun foto sesuai durasi slot; belum meniru seluruh efek/transisi khas video sumber dan tidak mempertahankan audio sumber.

## Persyaratan
- Python 3.10+
- FFmpeg + ffprobe terpasang dan tersedia di PATH
- Koneksi internet pada mesin backend untuk URL publik yang dapat diakses
- `yt-dlp` melalui requirements

## Menjalankan di Windows
1. Install Python dan FFmpeg. Pastikan `ffmpeg -version` dan `ffprobe -version` berjalan di Command Prompt.
2. Buka terminal pada folder `backend`.
3. Jalankan:
   ```bash
   py -m venv .venv
   .venv\\Scripts\\activate
   pip install -r requirements.txt
   uvicorn main:app --host 127.0.0.1 --port 8000
   ```
4. Buka `frontend/index.html` di browser. Jika browser memblokir request dari file lokal, jalankan server statis dari folder `frontend`:
   ```bash
   py -m http.server 5500
   ```
   lalu buka `http://127.0.0.1:5500`.
5. Backend tetap berjalan di `http://127.0.0.1:8000`.

## Android / Termux
MVP ini dirancang untuk dijalankan di komputer/server Linux. Di Android, instalasi OpenCV dan FFmpeg bisa berbeda dan mungkin tidak stabil. Untuk penggunaan dari HP, deploy folder `backend` ke VPS/container Linux, lalu set URL API di browser:
```js
localStorage.setItem("JJ_API","https://alamat-backend-lu");
```
Jalankan ini di console browser sebelum memakai web. Untuk produksi, ganti CORS `*` dengan domain frontend dan tambahkan autentikasi, batas ukuran file, kuota, serta pembersihan project.

## API
- `GET /api/health`
- `POST /api/import` JSON `{ "url": "https://www.tiktok.com/..." }`
- `POST /api/{job}/photo/{slot}` multipart field `file`
- `POST /api/{job}/render`

## Catatan hak cipta
Gunakan hanya konten yang lu miliki atau punya izin untuk diproses. Jangan mencoba mengakses konten privat atau melewati pembatasan platform.
