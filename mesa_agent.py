"""
Mesa Agent — runs on each participant laptop.
Captures microphone audio, transcribes with faster-whisper, and streams
transcript chunks to the RunTables Concentrador server.
"""

import argparse
import asyncio
import json
import logging
import math
import os
import queue
import random
import string
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import httpx
import numpy as np

import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("mesa_agent")


# ── Fake transcript generator for --dry-run ────────────────────────────────────

_DRY_RUN_PHRASES = [
    "Necesitamos mejorar la comunicación entre equipos.",
    "El principal desafío es la integración de sistemas legacy.",
    "Propongo que revisemos el proceso de onboarding.",
    "La automatización podría reducir errores en un 40 por ciento.",
    "Deberíamos establecer métricas claras antes de lanzar.",
    "El cliente necesita visibilidad en tiempo real del estado.",
    "Hay consenso en que la seguridad es la prioridad número uno.",
    "¿Cómo manejamos el caso de falla del servidor principal?",
    "El equipo de QA necesita más tiempo para las pruebas de integración.",
    "Podríamos usar microservicios para escalar horizontalmente.",
]


def _dry_run_transcribe() -> str:
    n = random.randint(2, 5)
    return " ".join(random.choices(_DRY_RUN_PHRASES, k=n))


# ── Audio capture ──────────────────────────────────────────────────────────────

def _record_chunk(duration: int, sample_rate: int, channels: int) -> Optional[np.ndarray]:
    """Blocking: record `duration` seconds of audio. Returns float32 array."""
    import sounddevice as sd  # imported here so --dry-run doesn't require it

    frames = int(duration * sample_rate)
    try:
        audio = sd.rec(frames, samplerate=sample_rate, channels=channels, dtype="float32")
        sd.wait()
        return audio.flatten()
    except Exception as exc:
        logger.warning("Microphone error: %s", exc)
        return None


def _transcribe(audio: np.ndarray, model, sample_rate: int) -> str:
    """Transcribe a float32 numpy array with faster-whisper."""
    segments, _ = model.transcribe(audio, language=None, vad_filter=True)
    return " ".join(seg.text.strip() for seg in segments).strip()


# ── Async sender with local queue ─────────────────────────────────────────────

class TranscriptSender:
    def __init__(self, server_url: str, mesa_id: str):
        self.server_url = server_url.rstrip("/")
        self.mesa_id = mesa_id
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=config.MAX_QUEUE_SIZE)
        self._running = True

    async def enqueue(self, text: str, duration: float) -> None:
        payload = {
            "mesa_id": self.mesa_id,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "text": text,
            "duration_seconds": duration,
        }
        try:
            self._queue.put_nowait(payload)
        except asyncio.QueueFull:
            logger.warning("Local queue full — dropping oldest chunk")
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            await self._queue.put(payload)

    async def run(self) -> None:
        async with httpx.AsyncClient(timeout=15.0) as client:
            while self._running or not self._queue.empty():
                try:
                    payload = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue

                await self._send_with_retry(client, payload)

    async def _send_with_retry(self, client: httpx.AsyncClient, payload: dict) -> None:
        while True:
            try:
                r = await client.post(f"{self.server_url}/transcripts", json=payload)
                r.raise_for_status()
                return
            except Exception as exc:
                logger.warning(
                    "Server unreachable (%s). Retrying in %ds…",
                    exc,
                    config.RETRY_INTERVAL,
                )
                await asyncio.sleep(config.RETRY_INTERVAL)

    async def send_done(self) -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                await client.post(
                    f"{self.server_url}/mesa_done",
                    json={"mesa_id": self.mesa_id},
                )
                logger.info("Sent /mesa_done for %s", self.mesa_id)
            except Exception as exc:
                logger.warning("Could not send mesa_done: %s", exc)

    def stop(self) -> None:
        self._running = False


# ── Main agent loop ────────────────────────────────────────────────────────────

async def run_agent(mesa_id: str, server_url: str, dry_run: bool) -> None:
    model = None
    if not dry_run:
        from faster_whisper import WhisperModel
        logger.info("Loading Whisper model '%s'…", config.WHISPER_MODEL)
        model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
        logger.info("Whisper ready.")
    else:
        logger.info("DRY RUN mode — no microphone or Whisper needed.")

    sender = TranscriptSender(server_url, mesa_id)
    sender_task = asyncio.create_task(sender.run())

    loop = asyncio.get_event_loop()
    stop_event = asyncio.Event()

    def _handle_sigint():
        logger.info("Ctrl+C received — finishing…")
        stop_event.set()

    try:
        loop.add_signal_handler(__import__("signal").SIGINT, _handle_sigint)
    except NotImplementedError:
        pass  # Windows

    print(f"\n[{mesa_id}] Iniciando captura — servidor: {server_url}")
    print(f"[{mesa_id}] Presiona Ctrl+C para finalizar.\n")

    chunk_count = 0
    while not stop_event.is_set():
        start = time.monotonic()

        if dry_run:
            await asyncio.sleep(config.CHUNK_SECONDS)
            text = _dry_run_transcribe()
        else:
            # Record in thread so async loop stays responsive
            audio = await loop.run_in_executor(
                None,
                _record_chunk,
                config.CHUNK_SECONDS,
                config.SAMPLE_RATE,
                config.CHANNELS,
            )
            if audio is None:
                logger.warning("Skipping chunk — microphone error.")
                await asyncio.sleep(2)
                continue
            text = await loop.run_in_executor(
                None, _transcribe, audio, model, config.SAMPLE_RATE
            )

        duration = time.monotonic() - start

        if not text:
            logger.debug("Empty transcription — silence or noise.")
            continue

        chunk_count += 1
        ts = datetime.now().strftime("%H:%M:%S")
        preview = text[:80] + ("…" if len(text) > 80 else "")
        print(f"[{mesa_id}] {ts} → \"{preview}\"")

        await sender.enqueue(text, duration)

    # Drain the queue before exiting
    sender.stop()
    await asyncio.wait_for(sender_task, timeout=60)
    await sender.send_done()
    print(f"\n[{mesa_id}] Finalizado. {chunk_count} chunks enviados.")


# ── CLI ────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="RunTables Mesa Agent")
    parser.add_argument("--mesa", required=True, help='Table name, e.g. "Mesa 1"')
    parser.add_argument(
        "--server",
        default=config.SERVER_URL,
        help="Override server URL (default from config.py)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate fake transcripts without a microphone (for testing)",
    )
    args = parser.parse_args()

    asyncio.run(run_agent(args.mesa, args.server, args.dry_run))


if __name__ == "__main__":
    main()
