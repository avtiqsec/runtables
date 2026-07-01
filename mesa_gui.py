"""
Mesa Agent — interfaz gráfica de escritorio.
Reemplaza el uso de mesa_agent.py desde la terminal.
"""

import asyncio
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import customtkinter as ctk

sys.path.insert(0, str(Path(__file__).parent))
import config

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Event types for the inter-thread queue
_LOG    = "log"
_STATUS = "status"
_STATS  = "stats"
_TEXT   = "text"


# ── GUI application ────────────────────────────────────────────────────────────

class MesaApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("RunTables AI — Mesa Agent")
        self.geometry("660x680")
        self.resizable(False, True)

        self._stop_event  = threading.Event()
        self._gui_q: queue.Queue = queue.Queue()
        self._recording   = False
        self._start_ts: float | None = None
        self._chunks      = 0
        self._words       = 0

        self._build_ui()
        self._poll_queue()
        self._tick_timer()

    # ── UI construction ────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        # Header
        hdr = ctk.CTkFrame(self, corner_radius=0, fg_color="#2A2559", height=56)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(
            hdr, text="RunTables AI",
            font=ctk.CTkFont(size=21, weight="bold"),
            text_color="#007BDA",
        ).pack(side="left", padx=20)
        self._header_mesa = ctk.CTkLabel(
            hdr, text="", font=ctk.CTkFont(size=14), text_color="#a8a7a7",
        )
        self._header_mesa.pack(side="left")

        # Config panel
        cfg = ctk.CTkFrame(self, corner_radius=10)
        cfg.pack(fill="x", padx=14, pady=(12, 5))

        for label_text, attr, placeholder, default in [
            ("Nombre de mesa", "mesa_entry", 'Ej. "Mesa 1"',          ""),
            ("Servidor",       "server_entry", "http://IP:8000",       config.SERVER_URL),
        ]:
            row = ctk.CTkFrame(cfg, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=3)
            ctk.CTkLabel(row, text=label_text, width=140,
                         anchor="w", font=ctk.CTkFont(size=13)).pack(side="left")
            entry = ctk.CTkEntry(row, placeholder_text=placeholder, height=32)
            entry.pack(side="left", fill="x", expand=True)
            if default:
                entry.insert(0, default)
            setattr(self, attr, entry)

        chk_row = ctk.CTkFrame(cfg, fg_color="transparent")
        chk_row.pack(fill="x", padx=12, pady=(4, 10))
        self._dry_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            chk_row, text="Modo prueba (sin micrófono — genera texto falso)",
            variable=self._dry_var, font=ctk.CTkFont(size=13),
        ).pack(side="left")

        # Status strip
        status_bar = ctk.CTkFrame(self, corner_radius=10, height=44)
        status_bar.pack(fill="x", padx=14, pady=4)
        status_bar.pack_propagate(False)
        inner = ctk.CTkFrame(status_bar, fg_color="transparent")
        inner.place(relx=0.0, rely=0.5, anchor="w", x=16)
        self._dot = ctk.CTkLabel(
            inner, text="⬤", font=ctk.CTkFont(size=13), text_color="#706F6F",
        )
        self._dot.pack(side="left", padx=(0, 7))
        self._status_lbl = ctk.CTkLabel(
            inner, text="Sin iniciar", font=ctk.CTkFont(size=13),
        )
        self._status_lbl.pack(side="left")

        # Main button
        self._btn = ctk.CTkButton(
            self, text="⏺  INICIAR GRABACIÓN",
            font=ctk.CTkFont(size=17, weight="bold"),
            height=60, corner_radius=12,
            fg_color="#007BDA", hover_color="#005fa8",
            command=self._toggle,
        )
        self._btn.pack(fill="x", padx=14, pady=8)

        # Stats row
        stats = ctk.CTkFrame(self, corner_radius=10)
        stats.pack(fill="x", padx=14, pady=4)
        stats.columnconfigure((0, 1, 2), weight=1)
        self._chunks_var  = ctk.StringVar(value="0")
        self._words_var   = ctk.StringVar(value="0")
        self._elapsed_var = ctk.StringVar(value="0:00")
        for col, (var, label) in enumerate([
            (self._chunks_var,  "Chunks enviados"),
            (self._words_var,   "Palabras capturadas"),
            (self._elapsed_var, "Tiempo grabando"),
        ]):
            box = ctk.CTkFrame(stats, fg_color="transparent")
            box.grid(row=0, column=col, padx=8, pady=12, sticky="nsew")
            ctk.CTkLabel(
                box, textvariable=var,
                font=ctk.CTkFont(size=24, weight="bold"),
                text_color="#007BDA",
            ).pack()
            ctk.CTkLabel(
                box, text=label,
                font=ctk.CTkFont(size=11), text_color="#a8a7a7",
            ).pack()

        # Last transcription
        lt = ctk.CTkFrame(self, corner_radius=10)
        lt.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(
            lt, text="Último texto transcrito", anchor="w",
            font=ctk.CTkFont(size=11), text_color="#706F6F",
        ).pack(anchor="w", padx=14, pady=(8, 2))
        self._last_lbl = ctk.CTkLabel(
            lt, text="—", wraplength=600, anchor="w",
            justify="left", font=ctk.CTkFont(size=13),
        )
        self._last_lbl.pack(anchor="w", padx=14, pady=(0, 10))

        # Activity log
        log_f = ctk.CTkFrame(self, corner_radius=10)
        log_f.pack(fill="both", expand=True, padx=14, pady=(4, 14))
        ctk.CTkLabel(
            log_f, text="Actividad", anchor="w",
            font=ctk.CTkFont(size=11), text_color="#706F6F",
        ).pack(anchor="w", padx=14, pady=(8, 2))
        self._log = ctk.CTkTextbox(
            log_f, font=ctk.CTkFont(family="Courier", size=12),
            state="disabled", fg_color="#0d0b1f",
        )
        self._log.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── Inter-thread communication ─────────────────────────────────────────

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._gui_q.get_nowait()
                if kind == _LOG:
                    self._append_log(payload)
                elif kind == _STATUS:
                    self._set_status(*payload)
                elif kind == _STATS:
                    chunks, words = payload
                    self._chunks_var.set(str(chunks))
                    self._words_var.set(f"{words:,}")
                elif kind == _TEXT:
                    preview = payload[:110] + ("…" if len(payload) > 110 else "")
                    self._last_lbl.configure(text=f'"{preview}"')
        except queue.Empty:
            pass
        self.after(120, self._poll_queue)

    def _tick_timer(self) -> None:
        if self._recording and self._start_ts is not None:
            elapsed = int(time.monotonic() - self._start_ts)
            m, s = divmod(elapsed, 60)
            self._elapsed_var.set(f"{m}:{s:02d}")
        self.after(1000, self._tick_timer)

    # ── Helpers ────────────────────────────────────────────────────────────

    def _set_status(self, text: str, color: str) -> None:
        self._dot.configure(text_color=color)
        self._status_lbl.configure(text=text)

    def _append_log(self, line: str) -> None:
        self._log.configure(state="normal")
        ts = datetime.now().strftime("%H:%M:%S")
        self._log.insert("1.0", f"[{ts}]  {line}\n")
        self._log.configure(state="disabled")

    # ── Recording toggle ───────────────────────────────────────────────────

    def _toggle(self) -> None:
        if not self._recording:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self) -> None:
        mesa   = self.mesa_entry.get().strip()
        server = self.server_entry.get().strip()
        if not mesa:
            self._append_log("✗  Escribe el nombre de la mesa antes de iniciar.")
            return

        self._recording = True
        self._start_ts  = time.monotonic()
        self._chunks    = 0
        self._words     = 0

        self._btn.configure(
            text="⏹  DETENER GRABACIÓN",
            fg_color="#FF6720", hover_color="#cc4a10",
        )
        self.mesa_entry.configure(state="disabled")
        self.server_entry.configure(state="disabled")
        self._header_mesa.configure(text=f"  ·  {mesa}")
        self._set_status("Iniciando…", "#FF6720")
        self._stop_event.clear()

        threading.Thread(
            target=self._run_agent_thread,
            args=(mesa, server, self._dry_var.get()),
            daemon=True,
        ).start()

    def _run_agent_thread(self, mesa: str, server: str, dry_run: bool) -> None:
        """Wrapper that surfaces unhandled exceptions to the GUI."""
        try:
            asyncio.run(self._agent_main(mesa, server, dry_run))
        except Exception as exc:
            self._gui_q.put((_LOG, f"✗  Error fatal: {exc}"))
            self._gui_q.put((_STATUS, ("Error — ver log", "#FF6720")))
            self.after(0, self._on_recording_stopped)

    def _stop_recording(self) -> None:
        self._stop_event.set()
        # Immediate visual feedback — don't wait for the current chunk to finish
        self._btn.configure(
            text="⏳  Deteniendo…",
            state="disabled",
            fg_color="#706F6F",
            hover_color="#706F6F",
        )
        self._set_status("Deteniendo… (termina chunk actual)", "#FF6720")

    def _on_recording_stopped(self) -> None:
        self._recording = False
        self._btn.configure(
            text="⏺  INICIAR GRABACIÓN",
            state="normal",
            fg_color="#007BDA", hover_color="#005fa8",
        )
        self.mesa_entry.configure(state="normal")
        self.server_entry.configure(state="normal")
        self._set_status("Detenido", "#706F6F")

    def _on_close(self) -> None:
        self._stop_event.set()
        self.after(400, self.destroy)

    # ── Agent coroutine (background thread) ───────────────────────────────

    async def _agent_main(self, mesa: str, server: str, dry_run: bool) -> None:
        from mesa_agent import TranscriptSender, _dry_run_transcribe, _record_chunk, _transcribe

        emit = self._gui_q.put

        model = None
        if not dry_run:
            try:
                from faster_whisper import WhisperModel
                emit((_STATUS, ("Cargando Whisper…", "#FF6720")))
                emit((_LOG, "  Cargando modelo Whisper, espera un momento…"))
                model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
                emit((_LOG, "✓  Whisper listo."))
            except Exception as exc:
                emit((_LOG, f"✗  Error al cargar Whisper: {exc}"))
                emit((_STATUS, ("Error — Whisper falló", "#FF6720")))
                self.after(0, self._on_recording_stopped)
                return

        sender = TranscriptSender(server, mesa)
        sender_task = asyncio.create_task(sender.run())
        emit((_STATUS, ("● Grabando", "#22c55e")))
        emit((_LOG, f"✓  Sesión iniciada → {server}"))

        loop = asyncio.get_event_loop()

        while not self._stop_event.is_set():
            t0 = time.monotonic()
            chunk_num = self._chunks + 1

            if dry_run:
                emit((_LOG, f"🎙  [Chunk {chunk_num}] Generando texto de prueba…"))
                emit((_STATUS, ("🎙 Modo prueba…", "#22c55e")))
                await asyncio.sleep(config.CHUNK_SECONDS)
                if self._stop_event.is_set():
                    break
                text = _dry_run_transcribe()
            else:
                emit((_LOG, f"🎙  [Chunk {chunk_num}] Grabando {config.CHUNK_SECONDS}s de audio…"))
                emit((_STATUS, ("🎙 Grabando audio…", "#22c55e")))
                audio = await loop.run_in_executor(
                    None, _record_chunk,
                    config.CHUNK_SECONDS, config.SAMPLE_RATE, config.CHANNELS,
                )
                if audio is None:
                    emit((_LOG, "✗  Error de micrófono, reintentando en 2s…"))
                    emit((_STATUS, ("⚠ Error micrófono", "#FF6720")))
                    await asyncio.sleep(2)
                    continue
                emit((_LOG, f"⚙  [Chunk {chunk_num}] Transcribiendo…"))
                emit((_STATUS, ("⚙ Transcribiendo…", "#FF6720")))
                text = await loop.run_in_executor(
                    None, _transcribe, audio, model, config.SAMPLE_RATE,
                )

            if self._stop_event.is_set():
                break

            if not text:
                emit((_LOG, f"—  [Chunk {chunk_num}] Sin voz detectada, continuando…"))
                continue

            duration = time.monotonic() - t0
            self._chunks += 1
            self._words  += len(text.split())
            emit((_STATS, (self._chunks, self._words)))
            emit((_TEXT, text))
            emit((_STATUS, ("● Grabando", "#22c55e")))
            emit((_LOG, f"✓  [Chunk {self._chunks}] {len(text.split())} palabras enviadas al servidor"))
            await sender.enqueue(text, duration)

        # Graceful shutdown
        emit((_STATUS, ("Enviando cierre…", "#FF6720")))
        sender.stop()
        try:
            await asyncio.wait_for(sender_task, timeout=30)
        except asyncio.TimeoutError:
            pass
        await sender.send_done()
        emit((_LOG, "✓  Sesión finalizada y notificada al servidor."))
        self.after(0, self._on_recording_stopped)


# ── Entry point ────────────────────────────────────────────────────────────────

def main() -> None:
    app = MesaApp()
    app.mainloop()


if __name__ == "__main__":
    main()
