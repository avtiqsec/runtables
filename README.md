# RunTables AI

Distributed audio transcription and synthesis system for live multi-table workshop events.

## Architecture

```
[Mesa 1 laptop]  mesa_agent.py ──┐
[Mesa 2 laptop]  mesa_agent.py ──┤──► server.py (master laptop) ──► Claude API ──► HTML report
[Mesa N laptop]  mesa_agent.py ──┘
```

- **Mesa Agent** — captures mic audio, transcribes locally with Whisper (no internet needed), streams chunks to the server.
- **Concentrador** — FastAPI server that collects all transcripts and generates a structured report with Claude.

---

## Prerequisites

- Python 3.10+
- All laptops on the **same WiFi network**

### macOS
```bash
brew install portaudio ffmpeg
```

### Linux
```bash
sudo apt install portaudio19-dev ffmpeg
```

### Windows
```bash
pip install pipwin && pipwin install pyaudio
```

---

## Quick start (scripts)

```bash
cd runtables
./setup.sh          # crea el venv, instala dependencias y genera .env
```

`setup.sh` copia `.env.example` a `.env` la primera vez. Edita `.env` con tus claves reales
(`ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, etc.) — **nunca** las pongas directamente en `config.py`,
ya que ese archivo se versiona y `.env` no (está en `.gitignore`).

### 1. Laptop maestro — arrancar el servidor

```bash
./run_server.sh
```

Dashboard en `http://localhost:8000/`. Para saber la IP LAN del maestro:
```bash
ipconfig getifaddr en0   # macOS
# o: ip addr show        # Linux
```

### 2. Cada laptop de mesa — arrancar el agente

```bash
./run_mesa.sh "Mesa 1" http://192.168.1.100:8000
./run_mesa.sh "Mesa 2" http://192.168.1.100:8000
```

Si omites la URL del servidor, usa la de `.env` (`SERVER_URL`). Presiona **Ctrl+C** para
finalizar una mesa — envía `/mesa_done` automáticamente.

### 3. Generar el reporte

Desde el botón del dashboard, o:

```bash
curl -X POST http://localhost:8000/generar_reporte \
  -H "Content-Type: application/json" \
  -d '{"titulo_evento": "Workshop IA 2025", "organizacion": "IQSEC"}'
```

El reporte queda en `output/reporte_YYYYMMDD_HHMMSS.html` y `.json`.

---

## Probar sin micrófono

```bash
./run_mesa.sh "Mesa Test" http://localhost:8000 --dry-run
```

Genera frases falsas en español para probar todo el flujo sin hardware.

---

## Instalación manual (sin scripts)

```bash
cd runtables
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # y edítalo con tus claves
ANTHROPIC_API_KEY=sk-ant-... python server.py
python mesa_agent.py --mesa "Mesa 1" --server http://192.168.1.100:8000
```

---

## Configuration

Edit `.env` (recommended) or set environment variables directly:

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | *(required)* | Claude API key |
| `SERVER_URL` | `http://192.168.1.100:8000` | Concentrador address |
| `WHISPER_MODEL` | `base` | `tiny` / `base` / `small` / `medium` |
| `CHUNK_SECONDS` | `30` | Audio chunk size |
| `PORT` | `8000` | Server port |

---

## API endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Live dashboard |
| `GET` | `/status` | JSON status |
| `POST` | `/transcripts` | Receive a chunk |
| `POST` | `/mesa_done` | Mark a mesa finished |
| `POST` | `/generar_reporte` | Trigger Claude report |
| `GET` | `/reporte` | Last generated report |

---

## Output files

All files are saved to `output/`:
- `transcripts_YYYYMMDD.json` — raw transcripts (updated on every chunk)
- `reporte_YYYYMMDD_HHMMSS.json` — structured report
- `reporte_YYYYMMDD_HHMMSS.html` — self-contained presentation (shareable, print-ready)
