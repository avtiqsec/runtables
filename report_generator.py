import json
import logging
import os
from datetime import datetime
from pathlib import Path

import anthropic

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path(__file__).parent / "output"
OUTPUT_DIR.mkdir(exist_ok=True)


def _format_transcripts(transcripts_by_mesa: dict) -> str:
    parts = []
    for mesa_id, chunks in transcripts_by_mesa.items():
        parts.append(f"=== {mesa_id} ===")
        for chunk in chunks:
            ts = chunk.get("timestamp", "")
            text = chunk.get("text", "").strip()
            if text:
                parts.append(f"[{ts}] {text}")
        parts.append("")
    return "\n".join(parts)


def _count_words(transcripts_by_mesa: dict) -> dict:
    counts = {}
    for mesa_id, chunks in transcripts_by_mesa.items():
        counts[mesa_id] = sum(len(c.get("text", "").split()) for c in chunks)
    return counts


def _total_duration_minutes(transcripts_by_mesa: dict) -> float:
    total = sum(
        c.get("duration_seconds", 0)
        for chunks in transcripts_by_mesa.values()
        for c in chunks
    )
    return round(total / 60, 1)


def generate_report(
    transcripts_by_mesa: dict,
    event_metadata: dict | None = None,
) -> dict:
    metadata = event_metadata or {}
    titulo = metadata.get("titulo_evento", "Evento sin título")
    organizacion = metadata.get("organizacion", "")
    date_str = datetime.now().strftime("%Y-%m-%d")
    n_tables = len(transcripts_by_mesa)
    total_duration = _total_duration_minutes(transcripts_by_mesa)
    formatted = _format_transcripts(transcripts_by_mesa)

    prompt = f"""You are analyzing transcripts from a multi-table workshop event.
Each table had independent discussions captured via microphone.

EVENT: {titulo}
ORGANIZATION: {organizacion}
DATE: {date_str}
TABLES: {n_tables} tables, {total_duration} minutes total

TRANSCRIPTS BY TABLE:
{formatted}

Generate a structured report in JSON with this exact schema:
{{
  "resumen_ejecutivo": "2-3 sentence overall summary",
  "temas_globales": ["theme1", "theme2"],
  "por_mesa": [
    {{
      "mesa_id": "Mesa 1",
      "bullets": ["bullet1", "bullet2", "bullet3"],
      "temas": ["theme1", "theme2"],
      "palabras_clave": ["word1", "word2", "word3"],
      "participacion_relativa": 0.25
    }}
  ],
  "estadisticas": {{
    "total_palabras": 0,
    "duracion_minutos": 0,
    "mesa_mas_activa": "Mesa X",
    "mesa_menos_activa": "Mesa X",
    "distribucion_participacion": {{"Mesa 1": 0.25}}
  }},
  "preguntas_sin_resolver": ["question1"],
  "consensos": ["consensus1"],
  "proximos_pasos_sugeridos": ["step1", "step2"]
}}
Respond ONLY with valid JSON, no markdown, no preamble."""

    anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "")
    google_key    = os.environ.get("GOOGLE_API_KEY", "")
    gemini_model  = os.environ.get("GEMINI_MODEL", "gemini-1.5-pro")

    if not anthropic_key and not google_key:
        raise ValueError(
            "No hay API key configurada. Agrega ANTHROPIC_API_KEY o GOOGLE_API_KEY en el archivo .env"
        )

    if anthropic_key:
        logger.info("Generating report with Claude…")
        client = anthropic.Anthropic(api_key=anthropic_key)
        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = message.content[0].text.strip()
    else:
        logger.info("Generating report with Gemini (%s)…", gemini_model)
        import google.generativeai as genai  # lazy import — only needed when using Gemini
        genai.configure(api_key=google_key)
        model = genai.GenerativeModel(gemini_model)
        response = model.generate_content(prompt)
        raw = response.text.strip()
    report = json.loads(raw)

    # Compute participation stats from actual word counts
    word_counts = _count_words(transcripts_by_mesa)
    total_words = sum(word_counts.values()) or 1
    distribution = {mid: round(c / total_words, 4) for mid, c in word_counts.items()}
    report.setdefault("estadisticas", {})
    report["estadisticas"]["total_palabras"] = total_words
    report["estadisticas"]["duracion_minutos"] = total_duration
    report["estadisticas"]["distribucion_participacion"] = distribution
    if word_counts:
        report["estadisticas"]["mesa_mas_activa"] = max(word_counts, key=word_counts.get)
        report["estadisticas"]["mesa_menos_activa"] = min(word_counts, key=word_counts.get)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    html_path = OUTPUT_DIR / f"reporte_{timestamp}.html"
    _save_html_report(report, titulo, organizacion, date_str, html_path)
    report["html_path"] = str(html_path)

    json_path = OUTPUT_DIR / f"reporte_{timestamp}.json"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    report["json_path"] = str(json_path)

    logger.info("Report saved to %s and %s", html_path, json_path)
    return report


def _bar(fraction: float, width: int = 200) -> str:
    px = max(4, int(fraction * width))
    pct = round(fraction * 100, 1)
    return (
        f'<div class="bar-wrap">'
        f'<div class="bar" style="width:{px}px"></div>'
        f'<span class="bar-label">{pct}%</span>'
        f"</div>"
    )


def _save_html_report(
    report: dict,
    titulo: str,
    organizacion: str,
    date_str: str,
    path: Path,
) -> None:
    mesas_html = ""
    for mesa in report.get("por_mesa", []):
        mesa_id = mesa.get("mesa_id", "")
        bullets_html = "".join(f"<li>{b}</li>" for b in mesa.get("bullets", []))
        keywords_html = " ".join(
            f'<span class="tag">{k}</span>' for k in mesa.get("palabras_clave", [])
        )
        temas_html = " ".join(
            f'<span class="tag teal">{t}</span>' for t in mesa.get("temas", [])
        )
        dist = report.get("estadisticas", {}).get("distribucion_participacion", {})
        fraction = dist.get(mesa_id, 0)
        mesas_html += f"""
        <div class="card">
          <h3>{mesa_id}</h3>
          <div class="participation">{_bar(fraction)}</div>
          <ul class="bullets">{bullets_html}</ul>
          <div class="tags-row">{temas_html}</div>
          <div class="tags-row">{keywords_html}</div>
        </div>"""

    stats = report.get("estadisticas", {})
    dist = stats.get("distribucion_participacion", {})
    dist_rows = "".join(
        f"<tr><td>{mid}</td><td>{_bar(frac)}</td></tr>"
        for mid, frac in dist.items()
    )

    global_themes = " ".join(
        f'<span class="tag teal">{t}</span>' for t in report.get("temas_globales", [])
    )
    unresolved = "".join(
        f"<li>{q}</li>" for q in report.get("preguntas_sin_resolver", [])
    )
    consensos = "".join(f"<li>{c}</li>" for c in report.get("consensos", []))
    steps = "".join(
        f"<li>{s}</li>" for s in report.get("proximos_pasos_sugeridos", [])
    )

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{titulo} — Reporte</title>
<style>
  *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
         background: #f4f6f9; color: #2A2559; line-height: 1.6; padding: 2rem; }}
  .page {{ max-width: 960px; margin: 0 auto; }}
  header {{ background: #2A2559; color: #fff; border-radius: 12px;
            padding: 2rem 2.5rem; margin-bottom: 2rem; }}
  header h1 {{ font-size: 2rem; margin-bottom: .25rem; }}
  header .meta {{ opacity: .7; font-size: .9rem; }}
  .section {{ background: #fff; border-radius: 12px; padding: 1.75rem 2rem;
              margin-bottom: 1.5rem; box-shadow: 0 2px 8px rgba(0,0,0,.06); }}
  .section h2 {{ font-size: 1.25rem; color: #2A2559; margin-bottom: 1rem;
                border-bottom: 2px solid #e8eaf0; padding-bottom: .5rem; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
            gap: 1.25rem; }}
  .card {{ background: #f9fafc; border: 1px solid #e2e6ee; border-radius: 10px;
           padding: 1.25rem; }}
  .card h3 {{ font-size: 1.05rem; color: #2A2559; margin-bottom: .75rem; }}
  .bullets {{ padding-left: 1.25rem; }}
  .bullets li {{ margin-bottom: .35rem; font-size: .9rem; }}
  .tags-row {{ margin-top: .6rem; display: flex; flex-wrap: wrap; gap: .35rem; }}
  .tag {{ background: #e8eaf0; border-radius: 20px; padding: .2rem .65rem;
          font-size: .78rem; color: #444; }}
  .tag.teal {{ background: #dff2ef; color: #1a7a6e; }}
  .bar-wrap {{ display: flex; align-items: center; gap: .5rem; margin: .4rem 0; }}
  .bar {{ height: 12px; background: linear-gradient(90deg, #007BDA, #FF6720);
          border-radius: 6px; min-width: 4px; }}
  .bar-label {{ font-size: .8rem; color: #555; white-space: nowrap; }}
  table {{ width: 100%; border-collapse: collapse; }}
  td {{ padding: .5rem .75rem; border-bottom: 1px solid #eee; vertical-align: middle; }}
  td:first-child {{ font-weight: 600; white-space: nowrap; width: 120px; }}
  .stat-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
                gap: 1rem; margin-bottom: 1.25rem; }}
  .stat-box {{ background: #e8f3ff; border-radius: 8px; padding: 1rem;
               text-align: center; }}
  .stat-box .num {{ font-size: 1.75rem; font-weight: 700; color: #007BDA; }}
  .stat-box .lbl {{ font-size: .8rem; color: #666; margin-top: .2rem; }}
  ul.plain {{ padding-left: 1.25rem; }}
  ul.plain li {{ margin-bottom: .4rem; font-size: .92rem; }}
  @media print {{
    body {{ background: #fff; padding: .5rem; }}
    .section {{ box-shadow: none; border: 1px solid #ddd; }}
  }}
</style>
</head>
<body>
<div class="page">
  <header>
    <h1>{titulo}</h1>
    <div class="meta">{organizacion}{"  ·  " if organizacion else ""}{date_str}</div>
  </header>

  <div class="section">
    <h2>Resumen Ejecutivo</h2>
    <p>{report.get("resumen_ejecutivo", "")}</p>
  </div>

  <div class="section">
    <h2>Estadísticas</h2>
    <div class="stat-grid">
      <div class="stat-box">
        <div class="num">{stats.get("total_palabras", 0):,}</div>
        <div class="lbl">Palabras totales</div>
      </div>
      <div class="stat-box">
        <div class="num">{stats.get("duracion_minutos", 0)}</div>
        <div class="lbl">Minutos registrados</div>
      </div>
      <div class="stat-box">
        <div class="num">{len(dist)}</div>
        <div class="lbl">Mesas activas</div>
      </div>
      <div class="stat-box">
        <div class="num">{stats.get("mesa_mas_activa", "—")}</div>
        <div class="lbl">Mesa más activa</div>
      </div>
    </div>
    <h3 style="margin-bottom:.75rem;font-size:1rem;">Distribución de participación</h3>
    <table>{dist_rows}</table>
  </div>

  <div class="section">
    <h2>Temas Globales</h2>
    <div class="tags-row">{global_themes}</div>
  </div>

  <div class="section">
    <h2>Por Mesa</h2>
    <div class="cards">{mesas_html}</div>
  </div>

  <div class="section">
    <h2>Consensos Identificados</h2>
    <ul class="plain">{consensos}</ul>
  </div>

  <div class="section">
    <h2>Preguntas Sin Resolver</h2>
    <ul class="plain">{unresolved}</ul>
  </div>

  <div class="section">
    <h2>Próximos Pasos Sugeridos</h2>
    <ul class="plain">{steps}</ul>
  </div>
</div>
</body>
</html>"""

    path.write_text(html, encoding="utf-8")
