/* Public Kira v0.1 — frontend logic.
 * Text chat + RAG + citations + form routing are fully functional.
 * Voice (Whisper STT / Piper TTS) is wired to clean stub hooks on /ws/voice
 * and drops in during Step 2 without UI changes.
 */
"use strict";

const $ = (id) => document.getElementById(id);

const state = {
  privacyMode: "local",
  voiceOn: false,
  ws: null,
  sending: false,
  listening: false,
  micStream: null,
  analyser: null,
  audioLevel: 0,
  speaking: false,
};

/* ---------------- privacy badge & config ---------------- */

async function loadConfig() {
  try {
    const cfg = await (await fetch("/api/config")).json();
    state.privacyMode = cfg.privacy_mode;
    const badge = $("privacy-badge");
    if (cfg.privacy_mode === "cloud") {
      badge.textContent = "CLOUD API — EXCERPTS SENT";
      badge.className = "badge cloud";
    } else {
      badge.textContent = "LOCAL ONLY";
      badge.className = "badge local";
    }
  } catch {
    /* server unreachable — keep default LOCAL ONLY */
  }
}

/* ---------------- toast ---------------- */

let toastTimer = null;
function toast(msg, ms = 3500) {
  const el = $("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), ms);
}

/* ---------------- chat rendering ---------------- */

function addMessage(role, text) {
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  if (role === "assistant") renderAnswer(div, text);
  else div.textContent = text;
  $("chat").appendChild(div);
  div.scrollIntoView({ block: "end" });
  return div;
}

function systemNote(text) {
  addMessage("system", text);
}

/* Renders assistant text, turning [n] markers into clickable citations. */
function renderAnswer(el, text) {
  el.textContent = "";
  const re = /\[(\d+)\]/g;
  let last = 0;
  let m;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) el.appendChild(document.createTextNode(text.slice(last, m.index)));
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "cite";
    btn.textContent = `[${m[1]}]`;
    btn.addEventListener("click", () => openCitation(parseInt(m[1], 10)));
    el.appendChild(btn);
    last = re.lastIndex;
  }
  el.appendChild(document.createTextNode(text.slice(last)));
}

/* ---------------- citations drawer ---------------- */

function renderCitations(citations) {
  const list = $("citations");
  list.textContent = "";
  if (!citations || !citations.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "No sources retrieved for this answer.";
    list.appendChild(li);
    return;
  }
  citations.forEach((c, i) => {
    const li = document.createElement("li");
    li.id = `cite-${i + 1}`;
    const meta = document.createElement("div");
    meta.className = "cite-meta";
    let loc = `[${i + 1}] ${c.document} · ${c.section}`;
    if (c.page != null) loc += ` · p.${c.page}`;
    meta.textContent = loc;
    const body = document.createElement("div");
    body.className = "cite-text";
    body.textContent = c.text; // verbatim source text
    li.appendChild(meta);
    li.appendChild(body);
    li.addEventListener("click", () => li.classList.toggle("open"));
    list.appendChild(li);
  });
}

function openCitation(n) {
  const li = $(`cite-${n}`);
  if (!li) {
    toast("Citation not in the current list.");
    return;
  }
  li.classList.add("open");
  li.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

/* ---------------- chat send flow ---------------- */

async function sendMessage(text) {
  text = (text || "").trim();
  if (state.sending || !text) return;
  state.sending = true;
  $("send").disabled = true;
  addMessage("user", text);
  const pending = addMessage("assistant", "…");
  try {
    const r = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text }),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
    pending.remove();
    addMessage("assistant", data.answer);
    renderCitations(data.citations || []);
    if (data.form_routes && data.form_routes.length) {
      renderForms(data.form_routes);
      $("form-search").value = text;
    }
    if (state.voiceOn) requestSpeak(data.answer);
  } catch (err) {
    pending.remove();
    addMessage("error", `⚠ ${err.message}`);
  } finally {
    state.sending = false;
    $("send").disabled = false;
    $("input").focus();
  }
}

/* ---------------- forms routing drawer ---------------- */

function renderForms(forms) {
  const list = $("form-results");
  list.textContent = "";
  if (!forms || !forms.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "No matching form found.";
    list.appendChild(li);
    return;
  }
  forms.forEach((f) => {
    const li = document.createElement("li");
    li.className = "form-card";
    const title = document.createElement("div");
    title.innerHTML = `<span class="form-id"></span> — <span class="form-name"></span>`;
    title.querySelector(".form-id").textContent = f.form_id || "?";
    title.querySelector(".form-name").textContent = f.name || "";
    li.appendChild(title);
    const steps = f.routing || f.approval_steps || [];
    if (steps.length) {
      const ol = document.createElement("ol");
      steps.forEach((s) => {
        const li2 = document.createElement("li");
        li2.textContent = s;
        ol.appendChild(li2);
      });
      li.appendChild(ol);
    }
    (f.contacts || []).forEach((c) => {
      const d = document.createElement("div");
      d.className = "contact";
      d.textContent = `Contact: ${[c.role, c.name].filter(Boolean).join(" ")} ${c.email ? `<${c.email}>` : ""}`;
      li.appendChild(d);
    });
    if (f.notes) {
      const n = document.createElement("div");
      n.className = "notes";
      n.textContent = f.notes;
      li.appendChild(n);
    }
    list.appendChild(li);
  });
}

let formSearchTimer = null;
$("form-search").addEventListener("input", (e) => {
  clearTimeout(formSearchTimer);
  const q = e.target.value.trim();
  formSearchTimer = setTimeout(async () => {
    try {
      const r = await fetch(`/api/forms?q=${encodeURIComponent(q)}`);
      const data = await r.json();
      if (!q) {
        const list = $("form-results");
        list.textContent = "";
        const li = document.createElement("li");
        li.className = "empty";
        li.textContent = "Type a form name or number.";
        list.appendChild(li);
      } else {
        renderForms(data.forms);
      }
    } catch {
      /* ignore */
    }
  }, 250);
});

/* ---------------- indexed documents ---------------- */

async function refreshDocuments() {
  try {
    const r = await fetch("/api/documents");
    const data = await r.json();
    const list = $("documents");
    list.textContent = "";
    if (!data.documents.length) {
      const li = document.createElement("li");
      li.className = "empty";
      li.textContent = "Nothing indexed yet. Upload a PDF/MD/TXT or drop files in docs/drop/.";
      list.appendChild(li);
      return;
    }
    data.documents.forEach((d) => {
      const li = document.createElement("li");
      const span = document.createElement("span");
      span.textContent = `${d.name} (${d.chunks} chunks)`;
      const del = document.createElement("button");
      del.className = "doc-del";
      del.title = "Remove from index";
      del.textContent = "✕";
      del.addEventListener("click", async () => {
        await fetch(`/api/documents/${encodeURIComponent(d.name)}`, { method: "DELETE" });
        refreshDocuments();
      });
      li.appendChild(span);
      li.appendChild(del);
      list.appendChild(li);
    });
  } catch {
    /* ignore */
  }
}

$("file").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  toast(`Indexing ${file.name}…`);
  try {
    const r = await fetch("/api/documents", { method: "POST", body: fd });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
    toast(`Indexed ${data.indexed} — ${data.chunks} chunks.`);
    refreshDocuments();
  } catch (err) {
    toast(`⚠ ${err.message}`);
  } finally {
    e.target.value = "";
  }
});

/* ---------------- voice: toggle + stub WebSocket hooks ---------------- */

function toggleVoice() {
  state.voiceOn = !state.voiceOn;
  const btn = $("voice-toggle");
  btn.setAttribute("aria-pressed", String(state.voiceOn));
  btn.textContent = state.voiceOn ? "Voice: On" : "Voice: Off";
  $("voice-status").textContent = state.voiceOn
    ? "Voice hooks connected — Whisper STT / Piper TTS land in Step 2"
    : "Text mode — voice arrives in Step 2";
  if (state.voiceOn) connectVoiceWS();
  else if (state.ws) {
    state.ws.onclose = null;
    state.ws.close();
    state.ws = null;
  }
}

$("voice-toggle").addEventListener("click", toggleVoice);

function connectVoiceWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/voice`);
  ws.onmessage = (ev) => {
    let msg;
    try {
      msg = JSON.parse(ev.data);
    } catch {
      return;
    }
    if (msg.type === "stt_result") {
      state.listening = false;
      $("mic").classList.remove("listening");
      if (msg.stub || !msg.transcript) systemNote("🎙 " + (msg.message || "STT stub"));
      else sendMessage(msg.transcript); // Step 2: real transcript flows here
    } else if (msg.type === "tts_begin") {
      state.speaking = true;
    } else if (msg.type === "tts_done") {
      state.speaking = false;
      if (msg.message) systemNote("🔊 " + msg.message);
    } else if (msg.type === "error") {
      systemNote("⚠ " + msg.message);
    }
  };
  ws.onclose = () => {
    if (state.ws === ws) state.ws = null;
    if (state.voiceOn) setTimeout(() => state.voiceOn && connectVoiceWS(), 3000);
  };
  state.ws = ws;
}

function wsSend(obj) {
  if (state.ws && state.ws.readyState === WebSocket.OPEN) state.ws.send(JSON.stringify(obj));
}

/* Step 2: Piper TTS audio arrives here and drives the speaking ring. */
function requestSpeak(text) {
  wsSend({ type: "speak", text });
}

/* ---------------- push-to-talk (hold Spacebar / mic button) ---------------- */

async function startListening() {
  if (state.listening) return;
  if (!state.voiceOn) {
    toast("Enable Voice first (top-right toggle). Text chat works without it.");
    return;
  }
  state.listening = true;
  $("mic").classList.add("listening");
  wsSend({ type: "listen_start" });
  try {
    // Mic access also feeds the audio-reactive ring (100% client-side).
    state.micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = ctx.createMediaStreamSource(state.micStream);
    state.analyser = ctx.createAnalyser();
    state.analyser.fftSize = 256;
    src.connect(state.analyser);
  } catch {
    systemNote("⚠ Microphone access denied — check browser permissions.");
    state.listening = false;
    $("mic").classList.remove("listening");
  }
}

function stopListening() {
  if (!state.listening) return;
  state.listening = false;
  $("mic").classList.remove("listening");
  wsSend({ type: "listen_stop" });
  if (state.micStream) {
    state.micStream.getTracks().forEach((t) => t.stop());
    state.micStream = null;
  }
  state.analyser = null;
}

const micBtn = $("mic");
micBtn.addEventListener("mousedown", startListening);
micBtn.addEventListener("mouseup", stopListening);
micBtn.addEventListener("mouseleave", stopListening);
micBtn.addEventListener("touchstart", (e) => {
  e.preventDefault();
  startListening();
});
micBtn.addEventListener("touchend", (e) => {
  e.preventDefault();
  stopListening();
});

function isTyping(target) {
  return target && (target.tagName === "TEXTAREA" || target.tagName === "INPUT");
}

document.addEventListener("keydown", (e) => {
  if (e.code === "Space" && !isTyping(e.target) && !e.repeat) {
    e.preventDefault();
    startListening();
  }
});
document.addEventListener("keyup", (e) => {
  if (e.code === "Space" && !isTyping(e.target)) {
    e.preventDefault();
    stopListening();
  }
});

/* ---------------- audio-reactive speaking ring ---------------- */

const ringCanvas = $("ring");
const rctx = ringCanvas.getContext("2d");
let ringPhase = 0;

function drawRing() {
  const w = ringCanvas.width;
  const h = ringCanvas.height;
  const cx = w / 2;
  const cy = h / 2;
  rctx.clearRect(0, 0, w, h);

  let level = 0;
  if (state.analyser) {
    const buf = new Uint8Array(state.analyser.frequencyBinCount);
    state.analyser.getByteFrequencyData(buf);
    level = buf.reduce((a, b) => a + b, 0) / buf.length / 255;
  } else if (state.speaking) {
    level = 0.35 + 0.25 * Math.sin(ringPhase * 3); // stub pulse until Piper streams audio
  } else if (state.voiceOn) {
    level = 0.06 + 0.03 * Math.sin(ringPhase); // gentle idle breath
  }
  state.audioLevel = level;
  ringPhase += 0.05;

  const baseR = 108;
  const amp = state.voiceOn ? 4 + level * 16 : 2;
  rctx.beginPath();
  for (let a = 0; a <= Math.PI * 2 + 0.01; a += 0.05) {
    const wob = Math.sin(a * 6 + ringPhase * 2) * amp * (0.4 + level);
    const r = baseR + wob;
    const x = cx + r * Math.cos(a);
    const y = cy + r * Math.sin(a);
    if (a === 0) rctx.moveTo(x, y);
    else rctx.lineTo(x, y);
  }
  rctx.closePath();
  rctx.strokeStyle = !state.voiceOn
    ? "rgba(139, 152, 169, 0.35)"
    : state.listening
      ? "rgba(218, 54, 51, 0.9)"
      : `rgba(126, 224, 194, ${0.5 + level * 0.5})`;
  rctx.lineWidth = 3;
  rctx.stroke();

  requestAnimationFrame(drawRing);
}

/* ---------------- chat form + init ---------------- */

$("chat-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = $("input");
  const text = input.value;
  input.value = "";
  sendMessage(text);
});

$("input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    $("chat-form").requestSubmit();
  }
});

loadConfig();
refreshDocuments();
addMessage("system", "Welcome to Public Kira v0.1. Ask a question, or try “STD 215” to test form routing.");
drawRing();