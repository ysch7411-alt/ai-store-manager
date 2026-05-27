"""Main application entry point — AI Store Manager.

Multi-merchant AI phone receptionist system:
  SIP server → merchant identification → AI voice agent → audio bridge.

Supports StepFun, OpenAI, Gemini, Grok, and Deepgram AI backends.
"""

import asyncio
import signal
import sys
from typing import Optional

import structlog

from app.config import config
from app.sip_async.async_sip_server import AsyncSIPServer
from app.sip_async.async_call import AsyncCall
from app.bridge.audio_adapter import AudioAdapter
from app.bridge.call_session import CallSession
from app.ai.stepfun_client import StepFunRealtimeClient
from app.ai.openai_realtime import OpenAIRealtimeClient
from app.ai.gemini_live import GeminiLiveClient
from app.ai.grok_voice import GrokVoiceClient
from app.ai.deepgram_agent import DeepgramAgentClient
from app.ai.duplex_base import AiDuplexClient
from app.sip_handler import (
    init_merchant_module,
    shutdown_merchant_module,
    identify_merchant,
    get_system_prompt,
    get_greeting,
)

logger = structlog.get_logger(__name__)


def _create_ai_client(
    system_prompt: str,
    greeting: Optional[str] = None,
) -> AiDuplexClient:
    """Create AI client based on configured vendor.

    Args:
        system_prompt: System instructions for the AI agent.
        greeting: Optional greeting message spoken when session starts.

    Returns:
        Configured AiDuplexClient instance.

    Raises:
        ValueError: If vendor is unknown.
    """
    vendor = config.ai.vendor

    if vendor == "stepfun":
        return StepFunRealtimeClient(
            api_key=config.ai.stepfun_api_key,
            model=config.ai.stepfun_model,
            voice=config.ai.stepfun_voice,
            instructions=system_prompt,
            greeting=greeting,
            ws_endpoint=config.ai.stepfun_ws_endpoint,
        )
    elif vendor == "openai":
        return OpenAIRealtimeClient(
            api_key=config.ai.openai_api_key,
            ws_endpoint=config.ai.openai_ws_endpoint,
            model=config.ai.openai_model,
            instructions=system_prompt,
        )
    elif vendor == "gemini":
        return GeminiLiveClient(
            api_key=config.ai.gemini_api_key,
            model=config.ai.gemini_model,
            voice=config.ai.gemini_voice,
            instructions=system_prompt,
        )
    elif vendor == "grok":
        return GrokVoiceClient(
            api_key=config.ai.grok_api_key,
            ws_endpoint=config.ai.grok_ws_endpoint,
            model=config.ai.grok_model,
            voice=config.ai.grok_voice,
            instructions=system_prompt,
        )
    elif vendor == "deepgram":
        return DeepgramAgentClient(
            api_key=config.ai.deepgram_api_key,
            listen_model=config.ai.deepgram_listen_model,
            speak_model=config.ai.deepgram_speak_model,
            llm_model=config.ai.deepgram_llm_model,
            instructions=system_prompt,
        )
    else:
        raise ValueError(f"Unknown AI vendor: {vendor}")


async def _handle_incoming_call(call: AsyncCall) -> None:
    """Handle an incoming SIP call.

    1. Identify merchant from SIP Diversion/History-Info headers.
    2. Build merchant-specific system prompt and greeting.
    3. Create AI client and audio bridge.
    4. Setup the call for audio streaming.

    The AsyncSIPServer calls call.run() after this callback returns.

    Args:
        call: The incoming AsyncCall instance.
    """
    call_id = call.call_id

    # --- Step 1: Identify merchant ---
    sip_headers = {}
    if hasattr(call.invite, 'headers'):
        sip_headers = call.invite.headers

    merchant = await identify_merchant(sip_headers)

    # --- Step 2: Build prompts ---
    system_prompt = get_system_prompt(merchant)
    greeting = get_greeting(merchant)

    logger.info(
        "incoming_call_handling",
        call_id=call_id,
        merchant=merchant.name if merchant else "default",
        category=merchant.category if merchant else "N/A",
    )

    # --- Step 3: Create AI client ---
    ai_client = _create_ai_client(
        system_prompt=system_prompt,
        greeting=greeting,
    )

    # --- Step 4: Create audio adapter and call session ---
    audio_adapter = AudioAdapter(
        uplink_capacity=config.audio.uplink_buf_frames,
        downlink_capacity=config.audio.downlink_buf_frames,
    )

    call_session = CallSession(
        audio_adapter=audio_adapter,
        ai_client=ai_client,
    )

    # --- Step 5: Setup call (creates RTP session, audio bridge) ---
    await call.setup(
        audio_adapter=audio_adapter,
        call_session=call_session,
    )

    logger.info(
        "call_setup_complete",
        call_id=call_id,
        rtp_port=call.local_rtp_port,
        vendor=config.ai.vendor,
    )


async def main() -> None:
    """Main entry point — start SIP server and wait for calls."""
    logger.info(
        "ai_store_manager_starting",
        vendor=config.ai.vendor,
        sip_port=config.sip.port,
        log_level=config.system.log_level,
    )

    # Initialize merchant module (database connection + router)
    try:
        await init_merchant_module()
        logger.info("merchant_module_initialized")
    except Exception as e:
        logger.warning(
            "merchant_module_init_failed_running_without_db",
            error=str(e),
        )

    # Create SIP server with callback
    sip_server = AsyncSIPServer(
        host="0.0.0.0",
        port=config.sip.port,
        call_callback=_handle_incoming_call,
    )

    # --- Graceful shutdown ---
    loop = asyncio.get_running_loop()
    shutdown_event = asyncio.Event()

    async def _shutdown() -> None:
        """Gracefully stop all services."""
        if shutdown_event.is_set():
            return
        shutdown_event.set()

        logger.info("shutting_down")
        await sip_server.stop()
        await shutdown_merchant_module()
        logger.info("shutdown_complete")

    def _signal_handler() -> None:
        asyncio.create_task(_shutdown())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal_handler)
        except NotImplementedError:
            # Windows doesn't support add_signal_handler
            pass

    # --- Run ---
    try:
        await sip_server.run()
    except asyncio.CancelledError:
        logger.info("main_task_cancelled")
    except Exception as e:
        logger.error("main_fatal_error", error=str(e), exc_info=True)
    finally:
        await _shutdown()


if __name__ == "__main__":
    asyncio.run(main())
