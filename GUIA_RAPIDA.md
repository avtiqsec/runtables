# RunTables AI — Guía de instalación y uso

---

## ¿Qué hace esta app?

Durante un taller con varias mesas de trabajo, cada laptop de mesa captura el audio del micrófono, lo transcribe localmente (sin internet) y lo envía al laptop del organizador. Al finalizar, el organizador genera con un clic un reporte estructurado con los puntos clave de cada mesa.

```
Laptop Mesa 1  ──┐
Laptop Mesa 2  ──┤──► Laptop Organizador ──► Reporte HTML
Laptop Mesa N  ──┘
```

---

## PARTE 1 — Instalación (se hace una sola vez por laptop)

### Requisito previo: Python 3.10 o superior

Abre una terminal y escribe:

```
python3 --version
```

Si aparece `Python 3.10.x` o mayor, continúa. Si no, descarga Python desde
**https://www.python.org/downloads** e instálalo.

---

### Requisito previo: herramientas de audio

**macOS**
```
brew install portaudio ffmpeg
```
> Si no tienes Homebrew: https://brew.sh

**Windows**
```
pip install pipwin
pipwin install pyaudio
```
También descarga e instala **ffmpeg** desde https://ffmpeg.org/download.html
y asegúrate de agregarlo al PATH.

**Linux (Ubuntu/Debian)**
```
sudo apt install portaudio19-dev ffmpeg
```

---

### Paso 1 — Copia la carpeta del proyecto al laptop

Copia la carpeta `runtables/` al laptop. Puede ser por USB, AirDrop, carpeta compartida, etc.

---

### Paso 2 — Instala las dependencias

Abre una terminal, entra a la carpeta del proyecto y ejecuta:

```
cd runtables
./setup.sh
```

Esto crea un entorno virtual de Python e instala todo automáticamente.
Tarda unos minutos la primera vez; después es instantáneo.

> **Windows:** en lugar de `./setup.sh` ejecuta:
> ```
> python -m venv venv
> venv\Scripts\activate
> pip install -r requirements.txt
> ```

---

### Paso 3 — Configura las claves (solo laptop organizador)

Abre el archivo `.env` con cualquier editor de texto y completa:

```
ANTHROPIC_API_KEY=sk-ant-...    ← tu clave de Anthropic (para generar el reporte)
SERVER_URL=http://192.168.X.X:8000  ← la IP LAN del laptop organizador
```

Para saber la IP LAN del laptop organizador:
- **macOS:** `ipconfig getifaddr en0` en la terminal, o  
  Ajustes → Wi-Fi → detalles de la red
- **Windows:** `ipconfig` en el símbolo del sistema, busca "Dirección IPv4"
- **Linux:** `ip addr show` o `hostname -I`

---

## PARTE 2 — Uso el día del evento

### Laptop ORGANIZADOR — arrancar el servidor

```
./run_server.sh
```

Verás algo como:
```
RunTables Concentrador — escuchando en 0.0.0.0:8000
Dashboard → http://localhost:8000/
```

El dashboard en **http://localhost:8000/** muestra en tiempo real cuántas mesas están conectadas y cuántos fragmentos han llegado.

---

### Laptops de MESA — arrancar el agente

Cada laptop de mesa ejecuta **una sola línea**, cambiando el nombre de la mesa y la IP del organizador:

```
./run_mesa.sh "Mesa 1" http://192.168.1.100:8000
./run_mesa.sh "Mesa 2" http://192.168.1.100:8000
./run_mesa.sh "Mesa 3" http://192.168.1.100:8000
```

Verás la transcripción en tiempo real:
```
[Mesa 1] 10:30:02 → "Necesitamos mejorar la comunicación entre equipos..."
[Mesa 1] 10:30:32 → "El principal desafío es la integración de sistemas..."
```

Para **detener** una mesa: presiona `Ctrl + C`. El agente avisa al servidor que esa mesa terminó.

---

### Generar el reporte final

Una vez que todas las mesas terminaron, en el laptop organizador:

**Opción A — desde el dashboard**
Abre http://localhost:8000/ en el navegador y haz clic en **"Generar Reporte"**.

**Opción B — desde la terminal**
```
curl -X POST http://localhost:8000/generar_reporte \
  -H "Content-Type: application/json" \
  -d '{"titulo_evento": "Workshop IA 2025", "organizacion": "IQSEC"}'
```

El reporte se guarda automáticamente en:
```
runtables/output/reporte_YYYYMMDD_HHMMSS.html   ← presentación lista para proyectar
runtables/output/reporte_YYYYMMDD_HHMMSS.json   ← datos estructurados
```

---

## Probar sin micrófono (modo prueba)

Para verificar que todo funciona antes del evento, sin necesitar micrófonos reales:

```
./run_mesa.sh "Mesa Test" http://localhost:8000 --dry-run
```

Genera frases en español automáticamente y las envía al servidor, igual que si fuera audio real.

---

## Resolución de problemas

| Problema | Solución |
|---|---|
| `command not found: ./setup.sh` | Ejecuta `bash setup.sh` en su lugar |
| El agente dice "Server unreachable" | Verifica que todos los laptops están en la misma red WiFi y que la IP en `.env` es correcta |
| "ANTHROPIC_API_KEY is not set" | Abre `.env` y agrega tu clave `sk-ant-...` |
| El reporte sale vacío | Verifica que hay transcripciones en `/status` antes de generarlo |
| El micrófono no graba | Verifica permisos de micrófono en Ajustes → Privacidad (macOS) |
| Error de Python en Windows | Asegúrate de usar Python 3.10+ y ejecutar desde el símbolo del sistema, no PowerShell |

---

## Resumen rápido (día del evento)

```
ORGANIZADOR:   cd runtables && ./run_server.sh

MESA 1:        cd runtables && ./run_mesa.sh "Mesa 1" http://IP_ORGANIZADOR:8000
MESA 2:        cd runtables && ./run_mesa.sh "Mesa 2" http://IP_ORGANIZADOR:8000
...

AL TERMINAR:   Ctrl+C en cada mesa → botón "Generar Reporte" en el dashboard
```
