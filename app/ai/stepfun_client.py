"""StepFun Realtime WebSocket client.

Implements the AiDuplexClient protocol for StepFun's realtime audio API.

Audio Flow (PCM16 @ 8kHz passthrough — no conversion needed):
- Input:  PCM16 @ 8kHz (320 bytes/20ms) → StepFun
- Output: StepFun → PCM16 @ 8kHz (variable size)

Endpoint: wss://api.stepfun.com/v1/realtime/audio
Auth:     Authorization: Bearer <STEPFUN_API_KEY>

Error handling returns silence (zeroed PCM16 bytes) on errors to keep the
pipeline running gracefully.
"""

import asyncio
import base64
import json
import os
import time
from typing import AsyncIterator, Dict, Optional

import structlog
import websockets
from websockets.client import WebSocketClientProtocol

from app.ai.duplex_base import AiDuplexBase, AiEvent, AiEventType

# Default StepFun API WebSocket endpoint
STEPFUN_WS_URL: str = "wss://api.stepfun.com/v1/realtime/audio"

# Silence: 320 bytes of zeroed PCM16 (20ms @ 8kHz, mono)
_SILENCE_20MS: bytes = b"\x00" * 320


class StepFunRealtimeClient(AiDuplexBase):
    """StepFun Realtime WebSocket client for bidirectional PCM16 audio.

    Connects to wss://api.stepfun.com/v1/realtime/audio with Bearer token
    authentication.  Audio format is PCM16 @ 8kHz mono — no resampling or
    codec conversion is required; raw PCM16 bytes flow through in both
    directions.

    Disconnects are handled gracefully: the client emits DISCONNECTED events
    and receive_chunks() yields silence instead of raising exceptions so
    the calling pipeline can keep running.

    Usage::

        import asyncio
        from app.ai.stepfun_client import StepFunRealtimeClient

        client = StepFunRealtimeClient(
            model="step-1o",
            instructions="You are a helpful voice assistant.",
        )
        await client.connect()

        async for chunk in client.receive_chunks():
            play_audio(chunk)  # PCM16 @ 8kHz

        await client.close()
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        voice: Optional[str] = None,
        instructions: str = "You are a helpful voice assistant.",
        greeting: Optional[str] = None,
        ws_endpoint: str = STEPFUN_WS_URL,
    ) -> None:
        """Initialize StepFun Realtime client.

        Args:
            api_key: StepFun API key. Falls back to STEPFUN_API_KEY env var.
            model: Model to use (e.g. "step-1o"). If None, defaults to
                   STEPFUN_MODEL env var or "step-1o".
            voice: Voice for TTS output.
            instructions: System prompt / instructions for the AI.
            greeting: Optional greeting message spoken when the session
                      starts.
            ws_endpoint: WebSocket endpoint URL. Overridable for testing.

        Raises:
            ValueError: If no API key is provided or found in the environment.
        """
        # Audio: PCM16 @ 8kHz, mono, 20ms frames
        self._sip_sample_rate: int = 8000
        self._frame_ms: int = 20

        super().__init__(sample_rate=self._sip_sample_rate, frame_ms=self._frame_ms)

        self._api_key: str = api_key or os.getenv("STEPFUN_API_KEY", "")
        if not self._api_key:
            raise ValueError(
                "StepFun API key not provided. Set STEPFUN_API_KEY env var "
                "or pass api_key to constructor."
            )

        self._model: str = (
            model
            or os.getenv("STEPFUN_MODEL", "step-1o")
        )
        self._voice: Optional[str] = voice
        self._instructions: str = instructions
        self._greeting: Optional[str] = greeting

        self._ws: Optional[WebSocketClientProtocol] = None
        self._ws_url: str = ws_endpoint

        # Event / audio queues (bounded to avoid unbounded memory growth)
        self._audio_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=100)
        self._event_queue: asyncio.Queue[AiEvent] = asyncio.Queue(maxsize=100)

        # Control primitives
        self._stop_event: asyncio.Event = asyncio.Event()
        self._session_created_event: asyncio.Event = asyncio.Event()
        self._session_updated_event: asyncio.Event = asyncio.Event()
        self._connect_error: Optional[str] = None
        self._message_handler_task: Optional[asyncio.Task[None]] = None

        # Stats
        self._audio_frames_sent: int = 0
        self._audio_chunks_received: int = 0

        self._logger: structlog.BoundLogger = structlog.get_logger(__name__)

    # ------------------------------------------------------------------
    # AiDuplexClient protocol implementation
    # ------------------------------------------------------------------

    async def connect(self) -> None:
        """Connect to StepFun Realtime API and perform the handshake.

        The handshake flow:
        1. Open a WebSocket to wss://api.stepfun.com/v1/realtime/audio
        2. Wait for the server's ``session.created`` event.
        3. Send a ``session.update`` with the desired audio configuration.
        4. Wait for the server's ``session.updated`` acknowledgement.
        5. (Optionally) send a greeting response.create.

        Raises:
            ConnectionError: If the WebSocket connection or handshake fails.
        """
        if self._connected:
            self._logger.debug("connect called but already connected")
            return

        try:
            headers: Dict[str, str] = {
                "Authorization": f"Bearer {self._api_key}",
            }

            async with asyncio.timeout(10.0):
                self._ws = await websockets.connect(
                    self._ws_url,
                    additional_headers=headers,
                    open_timeout=10.0,
                )

            self._connected = True
            self._stop_event.clear()
            self._session_created_event.clear()
            self._session_updated_event.clear()
            self._connect_error = None

            # Start the background message handler *before* waiting for
            # session.created so we don't miss the event.
            self._message_handler_task = asyncio.create_task(
                self._message_handler(),
                name="stepfun-message-handler",
            )

            self._logger.info("Waiting for session.created from StepFun...")
            await self._wait_for_event(
                self._session_created_event, "session.created", 5.0
            )

            self._logger.info("Configuring StepFun session...")
            await self._configure_session()

            self._logger.info("Waiting for session.updated from StepFun...")
            await self._wait_for_event(
                self._session_updated_event, "session.updated", 5.0
            )

            # Optionally send greeting
            if self._greeting:
                await self._send_greeting()
                self._logger.info("Greeting sent")

            self._logger.info(
                "StepFun Realtime connected",
                model=self._model,
                voice=self._voice,
            )

        except Exception as exc:
            self._connected = False
            raise ConnectionError(
                f"Failed to connect to StepFun Realtime: {exc}"
            ) from exc

    async def close(self) -> None:
        """Close the WebSocket connection and cancel background tasks."""
        if not self._connected:
            return

        self._connected = False
        self._stop_event.set()

        # Unblock audio/event consumers
        try:
            self._audio_queue.put_nowait(b"")
        except asyncio.QueueFull:
            pass

        # Cancel the message handler task
        if self._message_handler_task:
            self._message_handler_task.cancel()
            try:
                await self._message_handler_task
            except asyncio.CancelledError:
                self._logger.debug("Message handler task cancelled")

        # Close WebSocket
        if self._ws:
            await self._ws.close()

        self._logger.info("StepFun Realtime disconnected")

    async def send_pcm16_8k(self, frame_20ms: bytes) -> None:
        """Send a PCM16 @ 8kHz audio frame to StepFun.

        The frame is sent as a base64-encoded JSON message (the same
        wire format used by OpenAI / Grok Realtime APIs).

        Args:
            frame_20ms: 20ms of PCM16 @ 8kHz audio (320 bytes).

        Raises:
            ConnectionError: If the client is not connected.
            ValueError: If the frame is not exactly 320 bytes.
        """
        if not self._connected or not self._ws:
            raise ConnectionError("Not connected — call connect() first")

        if len(frame_20ms) != 320:
            raise ValueError(
                f"Expected 320 bytes PCM16 @ 8kHz (20ms), got {len(frame_20ms)}"
            )

        # StepFun Realtime accepts audio via JSON frames with base64 payload,
        # matching the OpenAI / Grok protocol.
        message: Dict[str, str] = {
            "type": "input_audio_buffer.append",
            "audio": base64.b64encode(frame_20ms).decode("utf-8"),
        }
        await self._ws.send(json.dumps(message))

        self._audio_frames_sent += 1
        if self._audio_frames_sent % 50 == 0:  # ~1 second
            self._logger.debug(
                "Audio frames sent", frames=self._audio_frames_sent
            )

    async def receive_chunks(self) -> AsyncIterator[bytes]:
        """Iterate over PCM16 @ 8kHz audio chunks received from StepFun.

        On error or disconnect the iterator yields silence (zeroed PCM16
        bytes) rather than raising, so the calling audio pipeline stays
        resilient.

        Yields:
            PCM16 @ 8kHz audio chunks (variable size).
        """
        while self._connected:
            try:
                chunk: bytes = await self._audio_queue.get()
                if not self._connected and chunk == b"":
                    break
                yield chunk
            except Exception as exc:
                self._logger.error("Audio stream error", error=str(exc))
                # Yield silence so downstream consumers don't crash.
                yield _SILENCE_20MS
                break

    async def events(self) -> AsyncIterator[AiEvent]:
        """Iterate over AI events (CONNECTED, DISCONNECTED, ERROR, etc.).

        Yields:
            AiEvent instances.
        """
        while self._connected:
            try:
                event: AiEvent = await self._event_queue.get()
                yield event
            except Exception as exc:
                self._logger.error("Event stream error", error=str(exc))
                break

    async def update_session(self, config: Dict) -> None:
        """Send a session.update message with the given configuration.

        Args:
            config: Arbitrary session configuration dictionary.  Merged
                    into a ``session.update`` JSON message.

        Raises:
            ConnectionError: If the client is not connected.
        """
        if not self._connected or not self._ws:
            raise ConnectionError("Not connected — call connect() first")

        message: Dict = {
            "type": "session.update",
            "session": config,
        }
        await self._ws.send(json.dumps(message))
        self._logger.info("Session updated", keys=list(config.keys()))

    async def ping(self) -> bool:
        """Check connection health via a WebSocket ping/pong.

        Returns:
            True if the WebSocket is alive, False otherwise.
        """
        if not self._connected or not self._ws:
            return False

        try:
            pong_waiter = await self._ws.ping()
            await asyncio.wait_for(pong_waiter, timeout=5.0)
            return True
        except (asyncio.TimeoutError, Exception):
            return False

    async def reconnect(self) -> None:
        """Close the current connection and reconnect.

        Raises:
            ConnectionError: If reconnection fails.
        """
        await self.close()
        await asyncio.sleep(1.0)
        await self.connect()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _wait_for_event(
        self, event: asyncio.Event, name: str, timeout: float
    ) -> None:
        """Wait for an asyncio.Event with a timeout.

        Periodically polls the event while also checking for a connection
        error that may have been recorded by the message handler.

        Args:
            event: The asyncio.Event to wait for.
            name: Human-readable event name for error messages.
            timeout: Maximum seconds to wait.

        Raises:
            ConnectionError: If the event doesn't fire within the timeout
                             or if a connection error was recorded.
        """
        async with asyncio.timeout(timeout):
            while True:
                if event.is_set():
                    return
                if self._connect_error is not None:
                    raise ConnectionError(
                        f"StepFun rejected {name}: {self._connect_error}"
                    )
                await asyncio.sleep(0.05)

    async def _configure_session(self) -> None:
        """Send the initial session.update with audio configuration.

        Configures PCM16 @ 8kHz mono audio for both input and output,
        matching the project's native telephony format.
        """
        if not self._ws:
            return

        session_config: Dict = {
            "type": "session.update",
            "session": {
                "model": self._model,
                "instructions": self._instructions,
                "audio": {
                    "input": {
                        "format": {
                            "type": "audio/pcm16",
                            "rate": 8000,
                            "channels": 1,
                        },
                    },
                    "output": {
                        "format": {
                            "type": "audio/pcm16",
                            "rate": 8000,
                            "channels": 1,
                        },
                    },
                    "turn_detection": {
                        "type": "server_vad",
                    },
                },
            },
        }

        if self._voice:
            session_config["session"]["voice"] = self._voice

        self._logger.info(
            "Configuring StepFun session",
            model=self._model,
            voice=self._voice,
            instructions_length=len(self._instructions),
            has_greeting=self._greeting is not None,
        )
        self._logger.debug(
            "StepFun session config", config=json.dumps(session_config)
        )

        await self._ws.send(json.dumps(session_config))

    async def _send_greeting(self) -> None:
        """Send a greeting response.create to trigger initial TTS."""
        if not self._ws or not self._greeting:
            return

        greeting_message: Dict = {
            "type": "response.create",
            "response": {
                "instructions": self._greeting,
                "conversation": "none",
                "output_modalities": ["audio"],
            },
        }
        await self._ws.send(json.dumps(greeting_message))
        self._logger.info(
            "Greeting request sent",
            greeting_preview=self._greeting[:50],
        )

    async def _message_handler(self) -> None:
        """Background task that reads WebSocket frames and dispatches them."""
        if not self._ws:
            return

        while not self._stop_event.is_set():
            try:
                message = await self._ws.recv()
                data: Dict = json.loads(message)
                await self._process_message(data)

            except websockets.exceptions.ConnectionClosed:
                self._logger.warning("StepFun WebSocket connection closed")
                self._connected = False
                self._stop_event.set()

                event: AiEvent = AiEvent(
                    type=AiEventType.DISCONNECTED,
                    timestamp=time.time(),
                )
                try:
                    self._event_queue.put_nowait(event)
                except asyncio.QueueFull:
                    self._logger.debug(
                        "Event queue full, dropping disconnect event"
                    )
                try:
                    self._audio_queue.put_nowait(b"")
                except asyncio.QueueFull:
                    pass
                break

            except json.JSONDecodeError as exc:
                self._logger.error(
                    "Failed to decode StepFun message", error=str(exc)
                )
            except Exception as exc:
                self._logger.error(
                    "StepFun message handler error", error=str(exc)
                )

    async def _process_message(self, data: Dict) -> None:
        """Dispatch a single StepFun server event.

        Args:
            data: Parsed JSON dictionary from the WebSocket.
        """
        msg_type: Optional[str] = data.get("type")
        self._logger.debug("StepFun event received", msg_type=msg_type)

        if msg_type == "session.created":
            self._session_created_event.set()
            await self._event_queue.put(
                AiEvent(
                    type=AiEventType.CONNECTED,
                    data=data.get("session"),
                    timestamp=time.time(),
                )
            )

        elif msg_type == "session.updated":
            self._session_updated_event.set()
            await self._event_queue.put(
                AiEvent(
                    type=AiEventType.SESSION_UPDATED,
                    data=data.get("session", {}),
                    timestamp=time.time(),
                )
            )

        elif msg_type == "input_audio_buffer.speech_started":
            await self._event_queue.put(
                AiEvent(
                    type=AiEventType.TRANSCRIPT_PARTIAL,
                    data={"event": "speech_started"},
                    timestamp=time.time(),
                )
            )

        elif msg_type == "input_audio_buffer.speech_stopped":
            await self._event_queue.put(
                AiEvent(
                    type=AiEventType.TRANSCRIPT_PARTIAL,
                    data={"event": "speech_stopped"},
                    timestamp=time.time(),
                )
            )

        elif msg_type in (
            "conversation.item.input_audio_transcription.completed",
        ):
            transcript: Optional[str] = data.get("transcript")
            if transcript:
                self._logger.info("User transcript", text=transcript)
                await self._event_queue.put(
                    AiEvent(
                        type=AiEventType.TRANSCRIPT_FINAL,
                        data={"text": transcript},
                        timestamp=time.time(),
                    )
                )

        elif msg_type in (
            "response.audio.delta",
            "response.output_audio.delta",
        ):
            # StepFun may use either event name; accept both.
            audio_b64: Optional[str] = data.get("delta")
            if audio_b64:
                try:
                    pcm16: bytes = base64.b64decode(audio_b64)
                    await self._audio_queue.put(pcm16)
                    self._audio_chunks_received += 1
                except Exception as exc:
                    self._logger.error(
                        "Failed to decode audio delta", error=str(exc)
                    )

        elif msg_type in (
            "response.audio_transcript.delta",
            "response.output_audio_transcript.delta",
            "response.output_audio_transcript.done",
        ):
            self._logger.info(
                "AI transcript",
                **{
                    k: data.get(k)
                    for k in ("delta", "transcript")
                    if k in data
                },
            )

        elif msg_type == "response.done":
            self._logger.debug("StepFun response.done")

        elif msg_type == "error":
            err: Dict = data.get("error", {})
            error_msg: str = err.get("message", str(err))
            self._connect_error = error_msg
            await self._event_queue.put(
                AiEvent(
                    type=AiEventType.ERROR,
                    error=error_msg,
                    data=err,
                    timestamp=time.time(),
                )
            )
            self._logger.error("StepFun error", error=err)

        else:
            self._logger.debug(
                "Unhandled StepFun event", msg_type=msg_type, data=data
            )
