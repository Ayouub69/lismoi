/* Lis-moi : application web (une seule page, sans dependance). */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const view = $("#view");
  const audio = $("#audio");
  const MEDIA_CACHE = "lismoi-media-v1";
  const RATES = [1, 1.25, 1.5, 1.75, 2, 0.8];

  const state = {
    docs: [],
    settings: null,
    voices: null,
    pollTimer: null,
    textCache: {},
  };

  // ------------------------------------------------------------------ utils
  class ApiError extends Error {
    constructor(message, status) { super(message); this.status = status; }
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function fmtTime(seconds) {
    if (!isFinite(seconds) || seconds < 0) seconds = 0;
    const s = Math.floor(seconds);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
    const mm = h ? String(m).padStart(2, "0") : String(m);
    return (h ? `${h}:` : "") + `${mm}:${String(r).padStart(2, "0")}`;
  }

  function fmtDuration(seconds) {
    const m = Math.round(seconds / 60);
    if (m < 1) return "moins d'une minute";
    if (m < 60) return `${m} min`;
    return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
  }

  function fmtDate(iso) {
    try {
      return new Date(iso).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    } catch { return ""; }
  }

  function estimateMinutes(chars) { return Math.max(1, Math.round(chars / 900)); }

  let toastTimer = null;
  function toast(message, ms = 2600) {
    const el = $("#toast");
    el.textContent = message;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, ms);
  }

  const store = {
    get(key, fallback = null) { try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); } catch { return fallback; } },
    set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* stockage indisponible */ } },
    remove(key) { try { localStorage.removeItem(key); } catch { /* ignore */ } },
  };

  // -------------------------------------------------------------------- API
  async function api(path, options = {}) {
    let response;
    try {
      response = await fetch(path, { credentials: "same-origin", ...options });
    } catch (err) {
      throw new ApiError("Réseau indisponible", 0);
    }
    if (response.status === 401) {
      renderLogin();
      throw new ApiError("Connexion requise", 401);
    }
    if (!response.ok) {
      let detail = response.statusText;
      try { detail = (await response.json()).detail || detail; } catch { /* pas de JSON */ }
      throw new ApiError(detail, response.status);
    }
    const type = response.headers.get("content-type") || "";
    return type.includes("json") ? response.json() : response;
  }

  const apiJson = (path, method, body) =>
    api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

  async function loadDocs() {
    try {
      state.docs = await api("/api/documents");
      store.set("lismoi.docs", state.docs);
    } catch (err) {
      if (err.status === 401) throw err;
      state.docs = store.get("lismoi.docs", []);
    }
    return state.docs;
  }

  async function loadSettings(force = false) {
    if (state.settings && !force) return state.settings;
    state.settings = await api("/api/settings");
    return state.settings;
  }

  async function loadVoices(force = false) {
    if (state.voices && !force) return state.voices;
    state.voices = await api("/api/voices");
    return state.voices;
  }

  // ---------------------------------------------------------------- routeur
  function stopPolling() { clearInterval(state.pollTimer); state.pollTimer = null; }
  function startPolling(fn, ms) { stopPolling(); state.pollTimer = setInterval(fn, ms); }

  function setTopbar(title, back) {
    $("#topbar-title").textContent = title;
    $("#back-button").hidden = !back;
  }

  function setTab(name) {
    $$("#tabbar a").forEach((a) => a.classList.toggle("active", a.dataset.tab === name));
  }

  async function route() {
    stopPolling();
    const hash = location.hash || "#/";
    try {
      if (hash === "#/" || hash === "") await renderLibrary();
      else if (hash === "#/add") await renderAdd();
      else if (hash === "#/settings") await renderSettings();
      else if (hash.startsWith("#/doc/")) await renderDoc(hash.slice(6));
      else location.hash = "#/";
    } catch (err) {
      if (err.status !== 401) {
        view.innerHTML = `<div class="empty"><div class="big">⚠️</div><p>${escapeHtml(err.message)}</p>
          <button class="btn" onclick="location.reload()">Recharger</button></div>`;
      }
    }
    window.scrollTo(0, 0);
  }

  // ----------------------------------------------------------------- vues
  function renderLogin() {
    stopPolling();
    setTopbar("Lis-moi", false);
    view.innerHTML = `
      <div class="login stack">
        <div class="logo">🎧</div>
        <h2 class="center">Lis-moi</h2>
        <p class="center muted">Entrez le mot de passe de l'application.</p>
        <input class="input" type="password" id="password" placeholder="Mot de passe" autocomplete="current-password">
        <button class="btn primary block" id="login-btn">Se connecter</button>
        <p class="error" id="login-error" hidden></p>
      </div>`;
    const submit = async () => {
      const button = $("#login-btn");
      button.disabled = true;
      try {
        await fetch("/api/login", {
          method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password: $("#password").value }),
        }).then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail || "Erreur"); });
        state.settings = null;
        await route();
      } catch (err) {
        $("#login-error").textContent = err.message;
        $("#login-error").hidden = false;
      } finally { button.disabled = false; }
    };
    $("#login-btn").addEventListener("click", submit);
    $("#password").addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
    $("#password").focus();
  }

  function statusChip(doc) {
    const map = { attente: ["En attente", "encours"], extraction: ["Extraction", "encours"], synthese: ["Synthèse vocale", "encours"], pret: ["Prêt", "pret"], erreur: ["Erreur", "erreur"] };
    const [label, cls] = map[doc.status] || [doc.status, ""];
    const detail = doc.status === "synthese" ? ` ${doc.progress}%` : "";
    return `<span class="chip ${cls}">${label}${detail}</span>`;
  }

  function docMeta(doc) {
    const parts = [fmtDate(doc.created_at)];
    if (doc.status === "pret") parts.push(fmtDuration(doc.duration));
    else if (doc.chars) parts.push(`≈ ${estimateMinutes(doc.chars)} min`);
    if (doc.status === "pret" && doc.position > 5 && doc.position < doc.duration - 5) {
      parts.push(`repris à ${fmtTime(doc.position)}`);
    } else if (doc.status === "pret" && doc.duration && doc.position >= doc.duration - 5) {
      parts.push("terminé ✓");
    }
    if (doc.summary_status === "pret") parts.push("résumé ✓");
    return parts.map(escapeHtml).join(" · ");
  }

  async function renderLibrary() {
    setTopbar("Lis-moi", false);
    setTab("library");
    const docs = await loadDocs();
    const draw = () => {
      if (!state.docs.length) {
        view.innerHTML = `<div class="empty"><div class="big">🎧</div>
          <p>Aucun document pour l'instant.</p>
          <a class="btn primary" href="#/add">Ajouter un document</a>
          <p class="small" style="margin-top:24px">Astuce : depuis n'importe quelle appli, partagez un PDF, une capture ou une page web vers le raccourci « Lis-moi ».</p></div>`;
        return;
      }
      view.innerHTML = state.docs.map((doc) => `
        <div class="card clickable" data-id="${doc.id}">
          <p class="card-title">${escapeHtml(doc.title)}</p>
          <div class="card-meta">${statusChip(doc)} <span>${docMeta(doc)}</span></div>
          ${["attente", "extraction", "synthese"].includes(doc.status) ? `<div class="progress"><div style="width:${doc.progress}%"></div></div>` : ""}
          ${doc.status === "erreur" ? `<p class="error">${escapeHtml(doc.error || "")}</p>` : ""}
        </div>`).join("");
      $$(".card[data-id]").forEach((card) => card.addEventListener("click", () => { location.hash = `#/doc/${card.dataset.id}`; }));
    };
    draw();
    const busy = () => state.docs.some((d) => ["attente", "extraction", "synthese"].includes(d.status) || ["generation", "synthese"].includes(d.summary_status));
    if (busy()) startPolling(async () => { await loadDocs(); draw(); if (!busy()) stopPolling(); }, 4000);
    void docs;
  }

  function voiceOptions(selected) {
    if (!state.voices) return "";
    const groups = {};
    for (const v of state.voices.voices) (groups[v.provider] ||= []).push(v);
    const labels = Object.fromEntries(state.voices.providers.map((p) => [p.name, p.label]));
    return Object.entries(groups).map(([provider, voices]) => `<optgroup label="${escapeHtml(labels[provider] || provider)}">
      ${voices.map((v) => `<option value="${escapeHtml(v.key)}" ${v.key === selected ? "selected" : ""}>${escapeHtml(v.name)}${v.description ? ` (${escapeHtml(v.description)})` : ""}</option>`).join("")}
    </optgroup>`).join("");
  }

  async function renderAdd() {
    setTopbar("Ajouter", false);
    setTab("add");
    const settings = await loadSettings();
    try { await loadVoices(); } catch { state.voices = { voices: [], providers: [] }; }
    view.innerHTML = `
      <div class="stack">
        <label class="btn primary block">📄 Choisir un fichier
          <input type="file" id="file-input" accept=".pdf,.docx,.txt,.md,.html,.htm,.epub,.png,.jpg,.jpeg,.heic,.webp,image/*,application/pdf">
        </label>
        <label class="btn block">📷 Photographier une page
          <input type="file" id="camera-input" accept="image/*" capture="environment">
        </label>
        <p class="small muted center">PDF, Word, images et captures d'écran, texte, pages web. Les images et PDF scannés sont lus par OCR${settings.ocr_available ? "" : " (désactivé : clé Anthropic manquante)"}.</p>

        <div class="card">
          <label class="field">Coller un texte
            <textarea id="text-input" placeholder="Collez ici le texte à écouter…"></textarea>
          </label>
          <label class="field">Ou un lien web
            <input class="input" type="url" id="url-input" placeholder="https://…" inputmode="url" autocapitalize="off">
          </label>
          <label class="field">Titre (optionnel)
            <input class="input" type="text" id="title-input" placeholder="Titre affiché dans la bibliothèque">
          </label>
          <label class="field">Voix
            <select id="voice-select">${voiceOptions(settings.default_voice)}</select>
          </label>
          <button class="btn primary block" id="submit-btn" style="margin-top:14px">Lire ce texte ou ce lien</button>
        </div>
        <div id="upload-status" hidden><div class="progress"><div id="upload-bar"></div></div><p class="small muted center" id="upload-text"></p></div>
      </div>`;

    const upload = (formData) => new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/documents");
      xhr.withCredentials = true;
      $("#upload-status").hidden = false;
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) {
          const pct = Math.round((e.loaded / e.total) * 100);
          $("#upload-bar").style.width = `${pct}%`;
          $("#upload-text").textContent = pct < 100 ? `Envoi… ${pct}%` : "Traitement en cours…";
        }
      };
      xhr.onload = () => {
        if (xhr.status === 401) { renderLogin(); reject(new ApiError("Connexion requise", 401)); return; }
        try {
          const data = JSON.parse(xhr.responseText);
          if (xhr.status >= 200 && xhr.status < 300) resolve(data);
          else reject(new ApiError(data.detail || "Erreur", xhr.status));
        } catch { reject(new ApiError("Réponse invalide du serveur", xhr.status)); }
      };
      xhr.onerror = () => reject(new ApiError("Réseau indisponible", 0));
      xhr.send(formData);
    });

    const send = async (formData) => {
      formData.append("voice", $("#voice-select").value || "");
      const title = $("#title-input").value.trim();
      if (title) formData.append("title", title);
      $("#submit-btn").disabled = true;
      try {
        const doc = await upload(formData);
        toast("Document ajouté, lecture en préparation");
        location.hash = `#/doc/${doc.id}`;
      } catch (err) {
        if (err.status !== 401) toast(err.message, 4000);
        $("#upload-status").hidden = true;
        $("#submit-btn").disabled = false;
      }
    };

    for (const id of ["#file-input", "#camera-input"]) {
      $(id).addEventListener("change", (e) => {
        const file = e.target.files && e.target.files[0];
        if (!file) return;
        const formData = new FormData();
        formData.append("file", file, file.name || "photo.jpg");
        send(formData);
      });
    }
    $("#submit-btn").addEventListener("click", () => {
      const text = $("#text-input").value.trim();
      const url = $("#url-input").value.trim();
      if (!text && !url) { toast("Collez un texte ou un lien d'abord."); return; }
      const formData = new FormData();
      if (url) formData.append("url", url); else formData.append("text", text);
      send(formData);
    });
  }

  async function renderDoc(id) {
    setTab("library");
    let doc = await api(`/api/documents/${id}`);
    setTopbar(doc.title, true);
    const settings = await loadSettings();
    let kind = player.doc && player.doc.id === id ? player.kind : "audio";

    const draw = () => {
      const inProgress = ["attente", "extraction", "synthese"].includes(doc.status);
      const summaryBusy = ["generation", "synthese"].includes(doc.summary_status);
      const currentUrl = kind === "summary" ? doc.summary_audio_url : doc.audio_url;
      const duration = kind === "summary" ? doc.summary_duration : doc.duration;
      const isCurrentNow = () => Boolean(player.doc && player.doc.id === doc.id && player.kind === kind);
      const isCurrent = isCurrentNow();
      const position = isCurrent ? audio.currentTime : resumePosition(doc, kind);

      view.innerHTML = `
        ${doc.status === "pret" ? `
        <div class="player">
          <p class="player-title">${escapeHtml(doc.title)}</p>
          <p class="player-sub">${kind === "summary" ? "Résumé" : "Document complet"} · ${fmtDuration(duration)} · ${escapeHtml(doc.voice || "voix par défaut")}</p>
          ${doc.summary_status === "pret" ? `<div class="btn-row" style="margin-top:10px">
            <button class="btn ${kind === "audio" ? "primary" : ""}" data-kind="audio">Document</button>
            <button class="btn ${kind === "summary" ? "primary" : ""}" data-kind="summary">Résumé</button></div>` : ""}
          <input type="range" class="player-slider" id="slider" min="0" max="${Math.max(1, Math.floor(duration))}" step="1" value="${Math.floor(position)}">
          <div class="player-times"><span id="time-current">${fmtTime(position)}</span><span id="time-remaining">−${fmtTime(duration - position)}</span></div>
          <div class="player-controls">
            <button class="round" data-seek="-15">−15</button>
            <button class="play" id="play-btn">${isCurrent && !audio.paused ? "❚❚" : "▶"}</button>
            <button class="round" data-seek="30">+30</button>
          </div>
          <div class="player-speed"><button id="speed-btn">Vitesse ${player.rate}×</button></div>
        </div>` : `
        <div class="card">
          <p class="card-title">${escapeHtml(doc.title)}</p>
          <div class="card-meta">${statusChip(doc)} <span>${docMeta(doc)}</span></div>
          ${inProgress ? `<div class="progress"><div style="width:${doc.progress}%"></div></div><p class="small muted" style="margin:8px 0 0">${escapeHtml(doc.step || "Patientez…")}</p>` : ""}
          ${doc.status === "erreur" ? `<p class="error">${escapeHtml(doc.error || "Erreur inconnue")}</p><button class="btn block" id="retry-btn" style="margin-top:10px">Réessayer</button>` : ""}
        </div>`}

        <h3>Résumé</h3>
        <div class="card">
          ${doc.summary_status === "pret" ? `<p class="small muted">Résumé disponible (${fmtDuration(doc.summary_duration)}).</p>
            <details><summary>Lire le résumé</summary><div class="text-view" id="summary-text">Chargement…</div></details>`
          : summaryBusy ? `<p class="small"><span class="chip encours">${doc.summary_status === "generation" ? "Rédaction du résumé" : "Synthèse vocale du résumé"}</span></p>`
          : doc.summary_status === "erreur" ? `<p class="error">${escapeHtml(doc.summary_error || "")}</p><button class="btn block" id="summary-btn">Réessayer le résumé</button>`
          : `<p class="small muted">Une version courte du document, rédigée par Claude puis lue par la même voix.</p>
             <button class="btn block" id="summary-btn" ${doc.status !== "pret" || !settings.ocr_available ? "disabled" : ""}>Générer un résumé</button>
             ${!settings.ocr_available ? `<p class="small muted">Ajoutez ANTHROPIC_API_KEY sur le serveur pour activer les résumés.</p>` : ""}`}
        </div>

        <h3>Texte</h3>
        <div class="card"><details id="text-details"><summary>Afficher le texte extrait</summary><div class="text-view" id="doc-text">Chargement…</div></details></div>

        <h3>Actions</h3>
        <div class="stack">
          ${doc.status === "pret" ? `<button class="btn block" id="offline-btn">…</button>` : ""}
          ${doc.status === "pret" || doc.status === "erreur" ? `<div class="card">
            <label class="field">Changer de voix (relance la synthèse)
              <select id="voice-select">${voiceOptions(doc.voice || settings.default_voice)}</select></label>
            <button class="btn block" id="voice-btn" style="margin-top:10px">Relire avec cette voix</button></div>` : ""}
          <button class="btn block danger" id="delete-btn">Supprimer ce document</button>
          <p class="small muted">${escapeHtml(doc.source_name || "")} · ${doc.chars ? `${doc.chars.toLocaleString("fr-FR")} caractères` : ""}</p>
        </div>`;

      // Lecteur
      if (doc.status === "pret") {
        $("#play-btn").addEventListener("click", () => {
          if (isCurrentNow()) player.toggle(); else player.load(doc, kind, true);
        });
        $$("[data-seek]").forEach((b) => b.addEventListener("click", () => {
          if (!isCurrentNow()) player.load(doc, kind, false);
          player.seekBy(Number(b.dataset.seek));
        }));
        $("#slider").addEventListener("input", (e) => { $("#time-current").textContent = fmtTime(Number(e.target.value)); });
        $("#slider").addEventListener("change", (e) => {
          if (!isCurrentNow()) player.load(doc, kind, false);
          player.seekTo(Number(e.target.value));
        });
        $("#speed-btn").addEventListener("click", () => { player.cycleRate(); $("#speed-btn").textContent = `Vitesse ${player.rate}×`; });
        $$("[data-kind]").forEach((b) => b.addEventListener("click", () => { kind = b.dataset.kind; draw(); }));
        refreshOfflineButton(currentUrl);
      }
      if (doc.status === "erreur") $("#retry-btn")?.addEventListener("click", async () => { doc = await apiJson(`/api/documents/${id}/retry`, "POST"); draw(); poll(); });
      $("#summary-btn")?.addEventListener("click", async () => {
        try { doc = await apiJson(`/api/documents/${id}/summary`, "POST"); draw(); poll(); }
        catch (err) { toast(err.message, 4000); }
      });
      $("#voice-btn")?.addEventListener("click", async () => {
        try {
          doc = await apiJson(`/api/documents/${id}/voice`, "POST", { voice: $("#voice-select").value });
          if (player.doc && player.doc.id === id) player.stop();
          delete state.textCache[id];
          draw(); poll();
        } catch (err) { toast(err.message, 4000); }
      });
      $("#delete-btn").addEventListener("click", async () => {
        if (!confirm("Supprimer ce document et son audio ?")) return;
        if (player.doc && player.doc.id === id) player.stop();
        await api(`/api/documents/${id}`, { method: "DELETE" });
        for (const url of [doc.audio_url, doc.summary_audio_url]) if (url) uncacheMedia(url);
        toast("Document supprimé");
        location.hash = "#/";
      });
      $("#text-details").addEventListener("toggle", (e) => { if (e.target.open) showText(); });
      $("#summary-text")?.closest("details")?.addEventListener("toggle", (e) => { if (e.target.open) showText(); });
    };

    const showText = async () => {
      if (!state.textCache[id]) {
        try { state.textCache[id] = await api(`/api/documents/${id}/text`); }
        catch (err) { $("#doc-text").textContent = err.message; return; }
      }
      const data = state.textCache[id];
      const textEl = $("#doc-text"); if (textEl) textEl.textContent = data.text || "(texte indisponible)";
      const sumEl = $("#summary-text"); if (sumEl) sumEl.textContent = data.summary || "(résumé indisponible)";
    };

    const refreshOfflineButton = async (url) => {
      const button = $("#offline-btn");
      if (!button || !url) return;
      const cached = await isMediaCached(url);
      button.textContent = cached ? "✓ Disponible hors ligne (retirer)" : "⬇ Télécharger pour écouter hors ligne";
      button.onclick = async () => {
        button.disabled = true;
        try {
          if (cached) { await uncacheMedia(url); toast("Retiré du mode hors ligne"); }
          else { button.textContent = "Téléchargement…"; await cacheMedia(url); toast("Disponible hors ligne"); }
        } catch (err) { toast(`Échec : ${err.message}`, 4000); }
        button.disabled = false;
        refreshOfflineButton(url);
      };
    };

    const poll = () => {
      startPolling(async () => {
        try { doc = await api(`/api/documents/${id}`); } catch { return; }
        const busy = ["attente", "extraction", "synthese"].includes(doc.status) || ["generation", "synthese"].includes(doc.summary_status);
        if (!busy) { stopPolling(); delete state.textCache[id]; }
        draw();
      }, 2500);
    };

    draw();
    if (["attente", "extraction", "synthese"].includes(doc.status) || ["generation", "synthese"].includes(doc.summary_status)) poll();
    player.onTick = (current, duration) => {
      if (!(player.doc && player.doc.id === id && player.kind === kind)) return;
      const slider = $("#slider");
      if (slider && document.activeElement !== slider) slider.value = Math.floor(current);
      const cur = $("#time-current"), rem = $("#time-remaining"), play = $("#play-btn");
      if (cur) cur.textContent = fmtTime(current);
      if (rem) rem.textContent = `−${fmtTime(duration - current)}`;
      if (play) play.textContent = audio.paused ? "▶" : "❚❚";
    };
  }

  async function renderSettings() {
    setTopbar("Réglages", false);
    setTab("settings");
    const settings = await loadSettings(true);
    let voicesError = "";
    try { await loadVoices(true); } catch (err) { voicesError = err.message; state.voices = { voices: [], providers: [], errors: {} }; }
    const cached = await listCachedMedia();
    const cachedDocs = cached.map((url) => {
      const m = url.match(/\/media\/([^/]+)\/(audio|summary)\.mp3/);
      const doc = m && state.docs.find((d) => d.id === m[1]);
      return { url, label: doc ? `${doc.title}${m[2] === "summary" ? " (résumé)" : ""}` : url };
    });
    const shortcutUrl = `${settings.base_url || location.origin}/api/documents`;

    view.innerHTML = `
      <h3>Voix par défaut</h3>
      <p class="small muted">Fournisseurs configurés : ${settings.providers.map((p) => escapeHtml(p.label)).join(", ") || "aucun"}.
        ${voicesError ? `<span class="error">${escapeHtml(voicesError)}</span>` : ""}
        ${Object.entries(state.voices.errors || {}).map(([k, v]) => `<span class="error">${escapeHtml(k)} : ${escapeHtml(v)}</span>`).join(" ")}</p>
      <div class="voice-list" id="voice-list">
        ${state.voices.voices.map((v) => `<div class="card ${v.key === settings.default_voice ? "selected" : ""}" data-key="${escapeHtml(v.key)}">
          <div class="grow"><p class="card-title">${escapeHtml(v.name)}</p>
          <div class="card-meta">${escapeHtml(v.provider)}${v.description ? ` · ${escapeHtml(v.description)}` : ""}${v.gender ? ` · ${escapeHtml(v.gender)}` : ""}</div></div>
          <button class="btn" data-preview="${escapeHtml(v.key)}">▶ Écouter</button>
          <button class="btn ${v.key === settings.default_voice ? "primary" : ""}" data-choose="${escapeHtml(v.key)}">${v.key === settings.default_voice ? "Choisie" : "Choisir"}</button>
        </div>`).join("") || `<p class="muted">Aucune voix disponible : ajoutez une clé GOOGLE_TTS_API_KEY, ELEVENLABS_API_KEY ou OPENAI_API_KEY sur le serveur.</p>`}
      </div>

      <h3>OCR et résumés (Claude)</h3>
      <div class="card"><p class="small">${settings.ocr_available ? `Activés, modèle <strong>${escapeHtml(settings.claude_model)}</strong>.` : "Désactivés : ajoutez ANTHROPIC_API_KEY dans le fichier .env du serveur."}</p></div>

      <h3>Raccourci iOS (bouton Partager)</h3>
      <div class="card">
        <p class="small">Dans l'app Raccourcis : nouveau raccourci → « Recevoir depuis la feuille de partage » (fichiers, images, PDF, texte, URL) → « Obtenir le contenu de l'URL » en POST, formulaire, vers :</p>
        <code class="token">${escapeHtml(shortcutUrl)}</code>
        <p class="small">En-tête <strong>Authorization</strong> : <em>Bearer</em> suivi du jeton ci-dessous. Champ du formulaire : <strong>file</strong> (fichier/image) ou <strong>url</strong> ou <strong>text</strong>.</p>
        <code class="token" id="token">${escapeHtml(settings.shortcut_token || "(définissez APP_PASSWORD et SECRET_KEY)")}</code>
        <button class="btn block" id="copy-token" style="margin-top:10px">Copier le jeton</button>
        <p class="small muted">Le guide détaillé est dans le dépôt : docs/RACCOURCI_IOS.md.</p>
      </div>

      <h3>Hors ligne</h3>
      <div class="card">
        ${cachedDocs.length ? `<ul class="small">${cachedDocs.map((c) => `<li>${escapeHtml(c.label)}</li>`).join("")}</ul>
          <button class="btn block" id="clear-cache">Retirer tous les audios hors ligne</button>` : `<p class="small muted">Aucun audio téléchargé. Sur la page d'un document, touchez « Télécharger pour écouter hors ligne ».</p>`}
      </div>

      <h3>Session</h3>
      <div class="stack">
        <button class="btn block" id="logout-btn">Se déconnecter</button>
        <p class="small muted center">Lis-moi · ${escapeHtml(settings.base_url || location.origin)}</p>
      </div>`;

    let previewAudio = null;
    $$("[data-preview]").forEach((b) => b.addEventListener("click", async () => {
      if (previewAudio) { previewAudio.pause(); previewAudio = null; }
      b.textContent = "…";
      previewAudio = new Audio(`/api/voices/preview?voice=${encodeURIComponent(b.dataset.preview)}`);
      previewAudio.onended = () => { b.textContent = "▶ Écouter"; };
      previewAudio.onerror = () => { b.textContent = "▶ Écouter"; toast("Aperçu indisponible pour cette voix", 3000); };
      try { await previewAudio.play(); b.textContent = "◼ Stop"; } catch { b.textContent = "▶ Écouter"; }
    }));
    $$("[data-choose]").forEach((b) => b.addEventListener("click", async () => {
      try {
        state.settings = await apiJson("/api/settings", "PUT", { default_voice: b.dataset.choose });
        toast("Voix par défaut enregistrée");
        renderSettings();
      } catch (err) { toast(err.message, 4000); }
    }));
    $("#copy-token").addEventListener("click", async () => {
      try { await navigator.clipboard.writeText($("#token").textContent); toast("Jeton copié"); }
      catch { toast("Copie impossible : sélectionnez le texte manuellement"); }
    });
    $("#clear-cache")?.addEventListener("click", async () => {
      await caches.delete(MEDIA_CACHE);
      toast("Audios hors ligne retirés");
      renderSettings();
    });
    $("#logout-btn").addEventListener("click", async () => {
      player.stop();
      await fetch("/api/logout", { method: "POST", credentials: "same-origin" });
      state.settings = null;
      renderLogin();
    });
  }

  // ---------------------------------------------------------------- lecteur
  function resumePosition(doc, kind) {
    const local = store.get(`lismoi.pos.${doc.id}.${kind}`);
    const server = kind === "summary" ? doc.summary_position : doc.position;
    const duration = kind === "summary" ? doc.summary_duration : doc.duration;
    const position = local !== null ? local : (server || 0);
    return position >= duration - 3 ? 0 : position;
  }

  const player = {
    doc: null,
    kind: "audio",
    rate: store.get("lismoi.rate", 1),
    onTick: null,
    lastServerSave: 0,

    load(doc, kind, autoplay) {
      this.savePosition(true);
      this.doc = doc;
      this.kind = kind;
      const url = kind === "summary" ? doc.summary_audio_url : doc.audio_url;
      audio.src = url;
      audio.load();
      const start = resumePosition(doc, kind);
      const applyStart = () => { if (start > 0) audio.currentTime = start; audio.playbackRate = this.rate; };
      audio.addEventListener("loadedmetadata", applyStart, { once: true });
      this.updateMini();
      this.updateMediaSession();
      if (autoplay) audio.play().catch(() => toast("Touchez ▶ pour lancer la lecture"));
    },
    toggle() {
      if (!this.doc) return;
      if (audio.paused) audio.play().catch(() => {}); else audio.pause();
    },
    stop() {
      this.savePosition(true);
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      this.doc = null;
      $("#miniplayer").hidden = true;
      if ("mediaSession" in navigator) navigator.mediaSession.metadata = null;
    },
    seekBy(delta) {
      const duration = audio.duration || (this.kind === "summary" ? this.doc.summary_duration : this.doc.duration) || 0;
      audio.currentTime = Math.min(Math.max(0, audio.currentTime + delta), Math.max(0, duration - 1));
    },
    seekTo(seconds) { audio.currentTime = seconds; },
    cycleRate() {
      const next = RATES[(RATES.indexOf(this.rate) + 1) % RATES.length] || 1;
      this.rate = next;
      audio.playbackRate = next;
      store.set("lismoi.rate", next);
    },
    savePosition(force) {
      if (!this.doc) return;
      const position = audio.currentTime || 0;
      store.set(`lismoi.pos.${this.doc.id}.${this.kind}`, position);
      const now = Date.now();
      if (force || now - this.lastServerSave > 15000) {
        this.lastServerSave = now;
        fetch(`/api/documents/${this.doc.id}/progress`, {
          method: "PATCH", credentials: "same-origin", keepalive: true,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ position, kind: this.kind }),
        }).catch(() => {});
        const cached = state.docs.find((d) => d.id === this.doc.id);
        if (cached) cached[this.kind === "summary" ? "summary_position" : "position"] = position;
      }
    },
    updateMini() {
      if (!this.doc) return;
      $("#miniplayer").hidden = false;
      $("#miniplayer-title").textContent = `${this.doc.title}${this.kind === "summary" ? " (résumé)" : ""}`;
      const duration = audio.duration || 0;
      $("#miniplayer-time").textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(duration)}`;
      $("#miniplayer-bar").style.width = duration ? `${(audio.currentTime / duration) * 100}%` : "0";
      $("#miniplayer-toggle").textContent = audio.paused ? "▶" : "❚❚";
    },
    updateMediaSession() {
      if (!("mediaSession" in navigator) || !this.doc) return;
      navigator.mediaSession.metadata = new MediaMetadata({
        title: this.doc.title,
        artist: this.kind === "summary" ? "Résumé · Lis-moi" : "Lis-moi",
        album: "Lis-moi",
        artwork: [{ src: "/static/icons/icon-512.png", sizes: "512x512", type: "image/png" }],
      });
    },
  };

  audio.addEventListener("timeupdate", () => {
    player.updateMini();
    if (player.onTick) player.onTick(audio.currentTime, audio.duration || 0);
    if (Math.floor(audio.currentTime) % 5 === 0) player.savePosition(false);
    if ("mediaSession" in navigator && audio.duration && "setPositionState" in navigator.mediaSession) {
      try { navigator.mediaSession.setPositionState({ duration: audio.duration, playbackRate: audio.playbackRate, position: audio.currentTime }); } catch { /* ignore */ }
    }
  });
  audio.addEventListener("play", () => { audio.playbackRate = player.rate; player.updateMini(); if (player.onTick) player.onTick(audio.currentTime, audio.duration || 0); });
  audio.addEventListener("pause", () => { player.savePosition(true); player.updateMini(); if (player.onTick) player.onTick(audio.currentTime, audio.duration || 0); });
  audio.addEventListener("ended", () => { player.savePosition(true); player.updateMini(); toast("Lecture terminée"); });
  audio.addEventListener("error", () => { if (player.doc) toast("Lecture impossible (audio indisponible ou hors ligne)", 4000); });
  window.addEventListener("pagehide", () => player.savePosition(true));

  if ("mediaSession" in navigator) {
    const ms = navigator.mediaSession;
    ms.setActionHandler("play", () => audio.play().catch(() => {}));
    ms.setActionHandler("pause", () => audio.pause());
    ms.setActionHandler("seekbackward", (d) => player.seekBy(-(d.seekOffset || 15)));
    ms.setActionHandler("seekforward", (d) => player.seekBy(d.seekOffset || 30));
    try { ms.setActionHandler("seekto", (d) => { if (d.seekTime != null) player.seekTo(d.seekTime); }); } catch { /* non pris en charge */ }
  }

  $("#miniplayer-toggle").addEventListener("click", () => player.toggle());
  $("#miniplayer-open").addEventListener("click", () => { if (player.doc) location.hash = `#/doc/${player.doc.id}`; });
  $("#back-button").addEventListener("click", () => { if (history.length > 1) history.back(); else location.hash = "#/"; });

  // ------------------------------------------------------------- hors ligne
  async function isMediaCached(url) {
    if (!("caches" in window)) return false;
    try { const cache = await caches.open(MEDIA_CACHE); return Boolean(await cache.match(url)); } catch { return false; }
  }
  async function cacheMedia(url) {
    const response = await fetch(url, { credentials: "same-origin" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const blob = await response.blob();
    const cache = await caches.open(MEDIA_CACHE);
    await cache.put(url, new Response(blob, { headers: { "Content-Type": "audio/mpeg", "Content-Length": String(blob.size) } }));
  }
  async function uncacheMedia(url) {
    try { const cache = await caches.open(MEDIA_CACHE); await cache.delete(url); } catch { /* ignore */ }
  }
  async function listCachedMedia() {
    if (!("caches" in window)) return [];
    try { const cache = await caches.open(MEDIA_CACHE); return (await cache.keys()).map((r) => new URL(r.url).pathname); } catch { return []; }
  }

  const updateOnline = () => { $("#online-status").hidden = navigator.onLine; };
  window.addEventListener("online", updateOnline);
  window.addEventListener("offline", updateOnline);
  updateOnline();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  window.addEventListener("hashchange", route);
  route();
})();
