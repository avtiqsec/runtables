import asyncio
import json
import logging
import os
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from typing import Optional

import aiofiles
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

import config
import report_generator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("server")

app = FastAPI(title="RunTables Concentrador")

# In-memory state
transcripts: dict[str, list[dict]] = defaultdict(list)
mesas_done: set[str] = set()
last_report: Optional[dict] = None
activity_log: deque = deque(maxlen=60)
_activity_counter = 0
_persist_lock = asyncio.Lock()

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)


# ── Pydantic models ────────────────────────────────────────────────────────────

class TranscriptChunk(BaseModel):
    mesa_id: str
    timestamp: str
    text: str
    duration_seconds: float = 0.0


class MesaDoneBody(BaseModel):
    mesa_id: str


class ReportRequest(BaseModel):
    titulo_evento: str = "Evento"
    organizacion: str = ""


# ── Helpers ────────────────────────────────────────────────────────────────────

def _add_activity(mesa_id: str, preview: str, kind: str = "chunk") -> None:
    global _activity_counter
    _activity_counter += 1
    activity_log.appendleft({
        "id":      _activity_counter,
        "time":    datetime.now().strftime("%H:%M:%S"),
        "mesa":    mesa_id,
        "preview": preview[:100],
        "type":    kind,
    })


async def _persist_transcripts() -> None:
    async with _persist_lock:
        ts = datetime.now().strftime("%Y%m%d")
        path = OUTPUT_DIR / f"transcripts_{ts}.json"
        data = dict(transcripts)
        async with aiofiles.open(path, "w", encoding="utf-8") as f:
            await f.write(json.dumps(data, ensure_ascii=False, indent=2))


# ── Endpoints ──────────────────────────────────────────────────────────────────

@app.post("/transcripts")
async def receive_transcript(chunk: TranscriptChunk):
    entry = chunk.model_dump()
    transcripts[chunk.mesa_id].append(entry)
    total = sum(len(v) for v in transcripts.values())
    _add_activity(chunk.mesa_id, chunk.text, "chunk")
    logger.info("[%s] +1 chunk (total %d) — %s…", chunk.mesa_id, total, chunk.text[:60])
    asyncio.create_task(_persist_transcripts())
    return {"status": "ok", "total_chunks": total}


@app.post("/mesa_done")
async def mesa_done(body: MesaDoneBody):
    mesas_done.add(body.mesa_id)
    _add_activity(body.mesa_id, "Sesión finalizada", "done")
    logger.info("Mesa finished: %s", body.mesa_id)
    return {"status": "ok", "mesa_id": body.mesa_id}


@app.get("/status")
async def status():
    word_counts = {
        mid: sum(len(c["text"].split()) for c in chunks)
        for mid, chunks in transcripts.items()
    }
    total_words = sum(word_counts.values())
    return {
        "mesas_connected":    len(transcripts),
        "mesas_done":         sorted(mesas_done),
        "total_chunks":       sum(len(v) for v in transcripts.values()),
        "total_words":        total_words,
        "word_count_per_mesa": word_counts,
        "chunks_per_mesa":    {mid: len(v) for mid, v in transcripts.items()},
    }


@app.get("/activity")
async def get_activity():
    return list(activity_log)


@app.post("/generar_reporte")
async def generar_reporte(req: ReportRequest):
    global last_report
    if not transcripts:
        return JSONResponse(
            {"error": "No hay transcripciones recibidas todavía."}, status_code=400
        )
    loop = asyncio.get_event_loop()
    try:
        report = await loop.run_in_executor(
            None,
            report_generator.generate_report,
            dict(transcripts),
            req.model_dump(),
        )
    except Exception as exc:
        logger.exception("Error generating report")
        return JSONResponse({"error": str(exc)}, status_code=500)
    last_report = report
    return report


@app.get("/reporte")
async def get_reporte():
    if last_report is None:
        return JSONResponse(
            {"error": "No se ha generado ningún reporte aún."}, status_code=404
        )
    return last_report


@app.get("/reporte/html", response_class=Response)
async def get_reporte_html():
    if last_report is None:
        return JSONResponse({"error": "Sin reporte."}, status_code=404)
    html_path = last_report.get("html_path", "")
    if not html_path or not Path(html_path).exists():
        return JSONResponse({"error": "Archivo HTML no encontrado."}, status_code=404)
    content = Path(html_path).read_text(encoding="utf-8")
    return Response(content=content, media_type="text/html; charset=utf-8")


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    return _DASHBOARD_HTML


# ── Dashboard HTML/JS (single-page, no external deps) ─────────────────────────

_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<title>RunTables AI — Dashboard</title>
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
     background:#0d0b1f;color:#e2e8f0;min-height:100vh;padding:0 0 3rem}
a{color:inherit;text-decoration:none}

/* ── header ── */
header{background:#2A2559;border-bottom:1px solid #1a1a40;padding:1rem 2rem;
       display:flex;align-items:center;justify-content:space-between}
header h1{font-size:1.4rem;font-weight:700;color:#007BDA}
header .sub{font-size:.85rem;color:#706F6F;margin-top:.15rem}
.conn{display:flex;align-items:center;gap:.5rem;font-size:.85rem;color:#706F6F}
.conn.ok{color:#22c55e}.conn.err{color:#FF6720}

/* ── layout ── */
.page{max-width:1100px;margin:0 auto;padding:1.5rem 1.5rem 0}
.section{margin-bottom:1.5rem}
.section h2{font-size:1rem;font-weight:600;color:#a8a7a7;text-transform:uppercase;
            letter-spacing:.05em;margin-bottom:.85rem}

/* ── stat cards ── */
.stats{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:1rem;
       margin-bottom:1.5rem}
.stat-card{background:#1e293b;border-radius:12px;padding:1.1rem 1.25rem}
.stat-card .num{font-size:2rem;font-weight:700;color:#007BDA;line-height:1}
.stat-card .lbl{font-size:.78rem;color:#706F6F;margin-top:.35rem}

/* ── mesa cards ── */
.mesa-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:1rem}
.mesa-card{background:#1e293b;border-radius:12px;padding:1.1rem 1.25rem}
.mesa-header{display:flex;align-items:center;gap:.55rem;margin-bottom:.75rem}
.mdot{width:9px;height:9px;border-radius:50%;background:#706F6F;flex-shrink:0}
.mdot.active{background:#22c55e}.mdot.done{background:#007BDA}
.mesa-name{font-weight:600;font-size:.95rem;flex:1}
.mesa-status{font-size:.75rem;color:#706F6F}
.bar-track{background:#0d0b1f;border-radius:6px;height:8px;margin-bottom:.7rem;overflow:hidden}
.bar-fill{height:100%;background:linear-gradient(90deg,#007BDA,#FF6720);
          border-radius:6px;width:0%;transition:width .4s}
.mesa-stats{font-size:.82rem;color:#a8a7a7}

/* ── activity feed ── */
.feed{background:#1e293b;border-radius:12px;padding:.75rem 1rem;max-height:240px;
      overflow-y:auto;display:flex;flex-direction:column;gap:.35rem}
.feed:empty::after{content:"Esperando actividad…";color:#706F6F;font-size:.85rem;
                   display:block;padding:.5rem 0}
.act-item{display:grid;grid-template-columns:70px 90px 1fr;gap:.5rem;
          font-size:.82rem;padding:.3rem 0;border-bottom:1px solid #0d0b1f}
.act-item:last-child{border-bottom:none}
.act-time{color:#706F6F;font-variant-numeric:tabular-nums;font-family:monospace}
.act-mesa{color:#007BDA;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.act-text{color:#a8a7a7;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.act-item.done .act-text{color:#22c55e}

/* ── report form ── */
.report-form{background:#1e293b;border-radius:12px;padding:1.25rem;display:flex;
             flex-wrap:wrap;gap:.75rem;align-items:flex-end}
.report-form label{font-size:.8rem;color:#706F6F;display:block;margin-bottom:.3rem}
.report-form input{background:#0d0b1f;border:1px solid #334155;border-radius:8px;
                   color:#e2e8f0;padding:.5rem .75rem;font-size:.9rem;width:100%}
.report-form input:focus{outline:none;border-color:#007BDA}
.field{flex:1;min-width:180px}
#gen-btn{background:#007BDA;color:#fff;border:none;border-radius:8px;
         padding:.65rem 1.5rem;font-size:.95rem;font-weight:600;cursor:pointer;
         height:38px;white-space:nowrap;transition:background .15s}
#gen-btn:hover:not(:disabled){background:#005fa8}
#gen-btn:disabled{opacity:.5;cursor:default}
.spinner{display:inline-block;width:14px;height:14px;border:2px solid #fff4;
         border-top-color:#fff;border-radius:50%;animation:spin .7s linear infinite;
         margin-right:.4rem;vertical-align:middle}
@keyframes spin{to{transform:rotate(360deg)}}

/* ── inline report ── */
#report-section{margin-top:1.25rem}
.report-box{background:#1e293b;border-radius:12px;padding:1.25rem}
.report-box h3{font-size:1rem;color:#007BDA;margin-bottom:.6rem}
.report-box p{font-size:.9rem;color:#cbd5e1;line-height:1.6;margin-bottom:1rem}
.theme-tags{display:flex;flex-wrap:wrap;gap:.4rem;margin-bottom:1rem}
.tag{background:#0d3461;border-radius:20px;padding:.2rem .7rem;font-size:.78rem;color:#bde0ff}
.tag.green{background:#14532d;color:#86efac}
.mesa-summary-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:.75rem;margin-bottom:1rem}
.mesa-summary{background:#0d0b1f;border-radius:8px;padding:.85rem 1rem}
.mesa-summary h4{color:#007BDA;font-size:.85rem;margin-bottom:.5rem}
.mesa-summary ul{padding-left:1.1rem;font-size:.82rem;color:#a8a7a7}
.mesa-summary ul li{margin-bottom:.25rem}
.report-actions{display:flex;gap:.75rem;margin-top:1rem;flex-wrap:wrap}
.report-actions a,.report-actions button{background:#1a2a4a;color:#7dd3fc;border:none;
  border-radius:8px;padding:.45rem 1rem;font-size:.85rem;cursor:pointer;text-decoration:none}
.report-actions a:hover,.report-actions button:hover{background:#005fa8;color:#fff}
</style>
</head>
<body>

<header>
  <div>
    <h1>RunTables AI</h1>
    <div class="sub">Concentrador &mdash; actualización en tiempo real</div>
  </div>
  <div class="conn" id="conn-status">● Conectando…</div>
</header>

<div class="page">

  <!-- Stats -->
  <div class="stats" id="stats-grid">
    <div class="stat-card"><div class="num" id="s-mesas">—</div><div class="lbl">Mesas conectadas</div></div>
    <div class="stat-card"><div class="num" id="s-done">—</div><div class="lbl">Mesas finalizadas</div></div>
    <div class="stat-card"><div class="num" id="s-chunks">—</div><div class="lbl">Chunks recibidos</div></div>
    <div class="stat-card"><div class="num" id="s-words">—</div><div class="lbl">Palabras totales</div></div>
  </div>

  <!-- Mesas -->
  <div class="section">
    <h2>Mesas</h2>
    <div class="mesa-grid" id="mesa-grid">
      <div style="color:#706F6F;font-size:.9rem;padding:.5rem 0">Esperando conexiones…</div>
    </div>
  </div>

  <!-- Activity -->
  <div class="section">
    <h2>Actividad reciente</h2>
    <div class="feed" id="activity-feed"></div>
  </div>

  <!-- Generate report -->
  <div class="section">
    <h2>Generar reporte</h2>
    <div class="report-form">
      <div class="field">
        <label for="titulo">Título del evento</label>
        <input id="titulo" placeholder="Workshop IA 2025" value="Workshop">
      </div>
      <div class="field">
        <label for="org">Organización</label>
        <input id="org" placeholder="IQSEC">
      </div>
      <button id="gen-btn" onclick="generateReport()">⚡ GENERAR REPORTE</button>
    </div>
    <div id="report-section"></div>
  </div>

</div>

<script>
"use strict";

const seenActivity = new Set();
let mesaMaxWords = 1;
const mesaCards = {};

// ── Polling ──────────────────────────────────────────────────────────────────

async function poll() {
  try {
    const [status, activity] = await Promise.all([
      fetch("/status").then(r => r.json()),
      fetch("/activity").then(r => r.json()),
    ]);
    updateStats(status);
    updateMesas(status);
    updateActivity(activity);
    setConn(true);
  } catch {
    setConn(false);
  }
}

function setConn(ok) {
  const el = document.getElementById("conn-status");
  el.textContent = ok ? "● En línea" : "○ Sin conexión";
  el.className = "conn " + (ok ? "ok" : "err");
}

// ── Stats ────────────────────────────────────────────────────────────────────

function updateStats(s) {
  document.getElementById("s-mesas").textContent  = s.mesas_connected;
  document.getElementById("s-done").textContent   = s.mesas_done.length;
  document.getElementById("s-chunks").textContent = s.total_chunks;
  document.getElementById("s-words").textContent  = (s.total_words || 0).toLocaleString("es-MX");
}

// ── Mesa cards ───────────────────────────────────────────────────────────────

function updateMesas(s) {
  const grid = document.getElementById("mesa-grid");
  const words = s.word_count_per_mesa || {};
  const chunks = s.chunks_per_mesa || {};
  const done = new Set(s.mesas_done || []);

  mesaMaxWords = Math.max(1, ...Object.values(words));

  const mesas = Object.keys(words).sort();
  if (mesas.length && grid.querySelector("[data-placeholder]")) grid.innerHTML = "";

  for (const id of mesas) {
    const w   = words[id] || 0;
    const ch  = chunks[id] || 0;
    const isDone = done.has(id);
    const pct = Math.round(w / mesaMaxWords * 100);

    if (!mesaCards[id]) {
      const card = document.createElement("div");
      card.className = "mesa-card";
      card.innerHTML = `
        <div class="mesa-header">
          <div class="mdot" id="dot-${eid(id)}"></div>
          <div class="mesa-name">${esc(id)}</div>
          <div class="mesa-status" id="st-${eid(id)}"></div>
        </div>
        <div class="bar-track"><div class="bar-fill" id="bar-${eid(id)}"></div></div>
        <div class="mesa-stats" id="ms-${eid(id)}"></div>`;
      grid.appendChild(card);
      mesaCards[id] = true;
    }

    const dot = document.getElementById("dot-" + eid(id));
    if (dot) dot.className = "mdot " + (isDone ? "done" : "active");
    setText("st-"  + eid(id), isDone ? "✓ Finalizada" : "● Activa");
    setText("bar-" + eid(id), null, `width:${pct}%`);
    setText("ms-"  + eid(id), `${w.toLocaleString("es-MX")} palabras · ${ch} chunks`);
  }
}

// ── Activity feed ────────────────────────────────────────────────────────────

function updateActivity(items) {
  const feed = document.getElementById("activity-feed");
  let added = false;
  for (const item of items) {
    if (seenActivity.has(item.id)) continue;
    seenActivity.add(item.id);
    const div = document.createElement("div");
    div.className = "act-item" + (item.type === "done" ? " done" : "");
    div.innerHTML = `
      <span class="act-time">${item.time}</span>
      <span class="act-mesa">${esc(item.mesa)}</span>
      <span class="act-text">${esc(item.preview)}</span>`;
    feed.prepend(div);
    added = true;
    while (feed.children.length > 40) feed.removeChild(feed.lastChild);
  }
}

// ── Report generation ────────────────────────────────────────────────────────

async function generateReport() {
  const btn    = document.getElementById("gen-btn");
  const titulo = document.getElementById("titulo").value.trim() || "Evento";
  const org    = document.getElementById("org").value.trim();

  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span>Generando…';

  try {
    const resp = await fetch("/generar_reporte", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ titulo_evento: titulo, organizacion: org }),
    });
    const report = await resp.json();
    if (report.error) throw new Error(report.error);
    renderReport(report, titulo, org);
  } catch (e) {
    document.getElementById("report-section").innerHTML =
      `<p style="color:#FF6720;margin-top:.75rem">Error: ${esc(e.message)}</p>`;
  } finally {
    btn.disabled = false;
    btn.innerHTML = "⚡ GENERAR REPORTE";
  }
}

function renderReport(r, titulo, org) {
  const stats  = r.estadisticas || {};
  const themes = (r.temas_globales || []).map(t => `<span class="tag">${esc(t)}</span>`).join("");
  const steps  = (r.proximos_pasos_sugeridos || []).map(s => `<li>${esc(s)}</li>`).join("");
  const consens = (r.consensos || []).map(s => `<li>${esc(s)}</li>`).join("");

  const mesaCards = (r.por_mesa || []).map(m => {
    const bullets = (m.bullets || []).map(b => `<li>${esc(b)}</li>`).join("");
    return `
      <div class="mesa-summary">
        <h4>${esc(m.mesa_id)}</h4>
        <ul>${bullets}</ul>
      </div>`;
  }).join("");

  const section = document.getElementById("report-section");
  section.innerHTML = `
    <div class="report-box">
      <h3>📋 ${esc(titulo)}${org ? " · " + esc(org) : ""}</h3>
      <p>${esc(r.resumen_ejecutivo || "")}</p>

      <div style="margin-bottom:.6rem;font-size:.82rem;color:#706F6F">Temas globales</div>
      <div class="theme-tags" style="margin-bottom:1rem">${themes}</div>

      <div style="margin-bottom:.6rem;font-size:.82rem;color:#706F6F">Por mesa</div>
      <div class="mesa-summary-grid">${mesaCards}</div>

      ${consens ? `<div style="margin-bottom:.6rem;font-size:.82rem;color:#706F6F">Consensos</div>
      <ul style="padding-left:1.1rem;font-size:.85rem;color:#a8a7a7;margin-bottom:1rem">${consens}</ul>` : ""}

      ${steps ? `<div style="margin-bottom:.6rem;font-size:.82rem;color:#706F6F">Próximos pasos</div>
      <ul style="padding-left:1.1rem;font-size:.85rem;color:#a8a7a7;margin-bottom:1rem">${steps}</ul>` : ""}

      <div class="report-actions">
        <a href="/reporte/html" target="_blank">📄 Abrir reporte HTML</a>
        <a href="/reporte" target="_blank">{ } JSON</a>
      </div>
    </div>`;
}

// ── Utils ─────────────────────────────────────────────────────────────────────

function esc(s) {
  return String(s || "")
    .replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")
    .replace(/"/g,"&quot;");
}

function eid(s) { return s.replace(/[^a-zA-Z0-9]/g, "_"); }

function setText(id, text, style) {
  const el = document.getElementById(id);
  if (!el) return;
  if (text !== null) el.textContent = text;
  if (style) el.style.cssText = style;
}

// ── Start ─────────────────────────────────────────────────────────────────────
poll();
setInterval(poll, 2000);
</script>
</body>
</html>"""


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print(f"\n  RunTables Concentrador — escuchando en 0.0.0.0:{port}")
    print(f"  Dashboard → http://localhost:{port}/\n")
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=False)
