(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const API_KEY = "JJ_API";
  let jobId = null;

  function cleanApi(value) {
    return String(value || "").trim().replace(/\/+$/, "");
  }
  function apiBase() {
    return cleanApi(localStorage.getItem(API_KEY));
  }
  function setStatus(message, isError = false) {
    $("status").textContent = message;
    $("status").style.color = isError ? "#ff9c9c" : "var(--yellow)";
  }
  async function api(path, options = {}) {
    const base = apiBase();
    if (!base) throw new Error("Isi dan simpan alamat backend server terlebih dahulu.");
    let response;
    try {
      response = await fetch(base + path, options);
    } catch (_) {
      throw new Error("Gagal menghubungi backend. Periksa URL server, status server, HTTPS, dan pengaturan CORS.");
    }
    const type = response.headers.get("content-type") || "";
    const data = type.includes("application/json") ? await response.json() : {};
    if (!response.ok) throw new Error(data.detail || `Server mengembalikan HTTP ${response.status}.`);
    return data;
  }
  async function checkBackend() {
    $("apiStatus").textContent = "Memeriksa backend...";
    try {
      const data = await api("/api/health");
      $("apiStatus").textContent = data.ok ? "Backend terhubung." : "Backend merespons tetapi status tidak valid.";
    } catch (e) {
      $("apiStatus").textContent = e.message;
    }
  }
  $("api").value = apiBase();
  $("saveApi").addEventListener("click", async () => {
    const value = cleanApi($("api").value);
    if (!/^https:\/\/[a-z0-9.-]+(?::\d+)?$/i.test(value)) {
      $("apiStatus").textContent = "Masukkan URL HTTPS backend yang valid, tanpa path tambahan.";
      return;
    }
    localStorage.setItem(API_KEY, value);
    await checkBackend();
  });

  $("import").addEventListener("click", async () => {
    const url = $("url").value.trim();
    if (!url) return setStatus("Tempel link TikTok terlebih dahulu.", true);
    $("import").disabled = true;
    $("editor").hidden = true;
    setStatus("Mengambil video dan menganalisis adegan. Tunggu proses selesai...");
    try {
      const data = await api("/api/import", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({url})
      });
      jobId = data.job;
      $("slots").replaceChildren();
      $("timeline").replaceChildren();
      $("result").replaceChildren();
      const sourceVideo = $("sourceVideo");
      sourceVideo.src = apiBase() + data.source_video;
      sourceVideo.load();
      $("timelineInfo").textContent = `Durasi video ${data.duration}s`;
      for (const slot of data.slots) {
        const card = document.createElement("article");
        card.className = "slot";
        const img = document.createElement("img");
        img.alt = `Pratinjau slot foto ${slot.index + 1}`;
        img.src = apiBase() + slot.thumbnail;
        const title = document.createElement("b");
        title.textContent = `Foto ${slot.index + 1}`;
        const time = document.createElement("small");
        time.textContent = `${slot.start}s – ${slot.end}s (${slot.duration}s)`;
        const input = document.createElement("input");
        input.type = "file";
        input.accept = "image/jpeg,image/png,image/webp";
        input.setAttribute("aria-label", `Ganti foto ${slot.index + 1}`);
        input.addEventListener("change", async () => {
          const file = input.files && input.files[0];
          if (!file) return;
          if (file.size > 12 * 1024 * 1024) {
            alert("Ukuran foto maksimal 12 MB.");
            input.value = "";
            return;
          }
          const form = new FormData();
          form.append("file", file);
          try {
            await api(`/api/${jobId}/photo/${slot.index}`, {method:"POST", body:form});
            img.src = URL.createObjectURL(file);
          } catch (e) { alert(e.message); }
        });
        card.append(img, title, time, input);
        $("slots").append(card);
        const marker = document.createElement("button");
        marker.type = "button";
        marker.title = `Adegan ${slot.index + 1}: ${slot.start}s sampai ${slot.end}s`;
        const markerImg = document.createElement("img");
        markerImg.src = img.src;
        markerImg.alt = "";
        const markerTime = document.createElement("small");
        markerTime.textContent = `${slot.start}s`;
        marker.append(markerImg, markerTime);
        marker.addEventListener("click", () => {
          sourceVideo.currentTime = Number(slot.start);
          sourceVideo.play().catch(() => {});
          $("timelineInfo").textContent = `Adegan ${slot.index + 1} · ${slot.start}s–${slot.end}s`;
          $("timeline").querySelectorAll("button").forEach(b => b.classList.remove("active"));
          marker.classList.add("active");
        });
        $("timeline").append(marker);
      }
      $("editor").hidden = false;
      setStatus(`Analisis selesai. ${data.slots.length} slot foto terdeteksi.`);
    } catch (e) {
      setStatus(e.message, true);
    } finally {
      $("import").disabled = false;
    }
  });

  $("render").addEventListener("click", async () => {
    if (!jobId) return;
    $("render").disabled = true;
    setStatus("Sedang merender video MP4...");
    try {
      const data = await api(`/api/${jobId}/render`, {method:"POST"});
      const video = document.createElement("video");
      video.controls = true;
      video.playsInline = true;
      video.src = apiBase() + data.video;
      const link = document.createElement("a");
      link.href = video.src;
      link.download = "hasil-jj.mp4";
      link.textContent = "Unduh hasil MP4";
      $("result").replaceChildren(video, link);
      setStatus("Render selesai.");
    } catch (e) {
      setStatus(e.message, true);
    } finally {
      $("render").disabled = false;
    }
  });

  if (apiBase()) checkBackend();
  else $("apiStatus").textContent = "Backend belum diatur. Isi URL server setelah backend berhasil di-deploy.";
})();
