"""Configuration module for AI Store Manager (extended from sip-to-ai).

All sensitive values read from environment variables.
"""

import os
from dataclasses import dataclass
from typing import Literal

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class AudioConfig:
    """Audio processing for telephony: G.711 μ-law 8kHz, 20ms frames."""

    FRAME_MS: int = 20
    SAMPLE_RATE: int = 8000
    uplink_buf_frames: int = 100
    downlink_buf_frames: int = 200

    @property
    def frame_ms(self) -> int:
        return self.FRAME_MS

    @property
    def sip_sr(self) -> int:
        return self.SAMPLE_RATE

    @property
    def ai_sr(self) -> int:
        return self.SAMPLE_RATE

    @property
    def frame_size_sip(self) -> int:
        return (self.sip_sr * self.frame_ms) // 1000

    @property
    def frame_size_ai(self) -> int:
        return (self.ai_sr * self.frame_ms) // 1000

    @property
    def bytes_per_frame_sip_pcm16(self) -> int:
        return self.frame_size_sip * 2

    @property
    def bytes_per_frame_sip(self) -> int:
        return self.bytes_per_frame_sip_pcm16

    @property
    def bytes_per_frame_ai_g711(self) -> int:
        return self.frame_size_ai

    @property
    def bytes_per_frame_ai(self) -> int:
        return self.bytes_per_frame_ai_g711


@dataclass(frozen=True)
class AIConfig:
    """AI service configuration — supports stepfun + legacy vendors."""

    vendor: Literal["openai", "deepgram", "gemini", "grok", "stepfun"] = "stepfun"
    agent_prompt_file: str = ""

    # OpenAI
    openai_api_key: str = ""
    openai_project: str = ""
    openai_organization: str = ""
    openai_ws_endpoint: str = "wss://api.openai.com/v1/realtime"
    openai_model: str = "gpt-realtime"

    # Deepgram
    deepgram_api_key: str = ""
    deepgram_listen_model: str = "nova-2"
    deepgram_speak_model: str = "aura-asteria-en"
    deepgram_llm_model: str = "gpt-4o-mini"

    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash-native-audio-preview-12-2025"
    gemini_voice: str = "Puck"

    # Grok
    grok_api_key: str = ""
    grok_ws_endpoint: str = "wss://api.x.ai/v1/realtime"
    grok_model: str = "grok-voice-think-fast-1.0"
    grok_voice: str = "eve"

    # StepFun (阶跃星辰)
    stepfun_api_key: str = ""
    stepfun_ws_endpoint: str = "wss://api.stepfun.com/v1/realtime/audio"
    stepfun_model: str = "step-audio-2.5-realtime"
    stepfun_voice: str = "zh-CN-XiaoxiaoNeural"


@dataclass(frozen=True)
class SIPConfig:
    """SIP configuration for incoming call handling."""

    domain: str = "localhost"
    transport_type: Literal["udp", "tcp"] = "udp"
    port: int = 5060


@dataclass(frozen=True)
class SystemConfig:
    """System-wide configuration."""

    log_level: str = "INFO"
    log_format: Literal["json", "text"] = "json"
    health_check_interval_sec: int = 30
    reconnect_delay_sec: int = 5
    max_reconnect_attempts: int = 3
    ai_connection_timeout_sec: int = 10


@dataclass(frozen=True)
class DatabaseConfig:
    """PostgreSQL database configuration."""

    url: str = ""
    pool_min: int = 2
    pool_max: int = 10


@dataclass(frozen=True)
class NotificationConfig:
    """Notification channels configuration."""

    wecom_webhook_url: str = ""
    aliyun_sms_access_key: str = ""
    aliyun_sms_secret: str = ""
    aliyun_sms_sign_name: str = ""
    aliyun_sms_template_code: str = ""


class Config:
    """Main configuration — all values from environment variables."""

    def __init__(self) -> None:
        self.audio = AudioConfig(
            uplink_buf_frames=int(os.getenv("UPLINK_BUF_FRAMES", "100")),
            downlink_buf_frames=int(os.getenv("DOWNLINK_BUF_FRAMES", "200")),
        )

        ai_vendor = os.getenv("AI_VENDOR", "stepfun").lower()
        valid = {"mock", "openai", "deepgram", "gemini", "grok", "stepfun"}
        if ai_vendor not in valid:
            ai_vendor = "stepfun"

        self.ai = AIConfig(
            vendor=ai_vendor,  # type: ignore
            agent_prompt_file=os.getenv("AGENT_PROMPT_FILE", ""),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            openai_project=os.getenv("OPENAI_PROJECT", os.getenv("OPENAI_PROJECT_ID", "")),
            openai_organization=os.getenv("OPENAI_ORGANIZATION", os.getenv("OPENAI_ORG_ID", "")),
            openai_ws_endpoint=os.getenv("OPENAI_WS_ENDPOINT", "wss://api.openai.com/v1/realtime"),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-realtime"),
            deepgram_api_key=os.getenv("DEEPGRAM_API_KEY", ""),
            deepgram_listen_model=os.getenv("DEEPGRAM_LISTEN_MODEL", "nova-2"),
            deepgram_speak_model=os.getenv("DEEPGRAM_SPEAK_MODEL", "aura-asteria-en"),
            deepgram_llm_model=os.getenv("DEEPGRAM_LLM_MODEL", "gpt-4o-mini"),
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025"),
            gemini_voice=os.getenv("GEMINI_VOICE", "Puck"),
            grok_api_key=os.getenv("XAI_API_KEY", ""),
            grok_ws_endpoint=os.getenv("GROK_WS_ENDPOINT", "wss://api.x.ai/v1/realtime"),
            grok_model=os.getenv("GROK_MODEL", "grok-voice-think-fast-1.0"),
            grok_voice=os.getenv("GROK_VOICE", "eve"),
            stepfun_api_key=os.getenv("STEPFUN_API_KEY", ""),
            stepfun_ws_endpoint=os.getenv("STEPFUN_WS_ENDPOINT", "wss://api.stepfun.com/v1/realtime/audio"),
            stepfun_model=os.getenv("STEPFUN_MODEL", "step-audio-2.5-realtime"),
            stepfun_voice=os.getenv("STEPFUN_VOICE", "zh-CN-XiaoxiaoNeural"),
        )

        self.sip = SIPConfig(
            domain=os.getenv("SIP_DOMAIN", "localhost"),
            transport_type=os.getenv("SIP_TRANSPORT_TYPE", "udp"),  # type: ignore
            port=int(os.getenv("SIP_PORT", "5060")),
        )

        self.system = SystemConfig(
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            log_format=os.getenv("LOG_FORMAT", "json"),  # type: ignore
            health_check_interval_sec=int(os.getenv("HEALTH_CHECK_INTERVAL_SEC", "30")),
            reconnect_delay_sec=int(os.getenv("RECONNECT_DELAY_SEC", "5")),
            max_reconnect_attempts=int(os.getenv("MAX_RECONNECT_ATTEMPTS", "3")),
            ai_connection_timeout_sec=int(os.getenv("AI_CONNECTION_TIMEOUT_SEC", "10")),
        )

        self.database = DatabaseConfig(
            url=os.getenv("DATABASE_URL", ""),
            pool_min=int(os.getenv("DB_POOL_MIN", "2")),
            pool_max=int(os.getenv("DB_POOL_MAX", "10")),
        )

        self.notification = NotificationConfig(
            wecom_webhook_url=os.getenv("WECOM_WEBHOOK_URL", ""),
            aliyun_sms_access_key=os.getenv("ALIYUN_SMS_ACCESS_KEY", ""),
            aliyun_sms_secret=os.getenv("ALIYUN_SMS_SECRET", ""),
            aliyun_sms_sign_name=os.getenv("ALIYUN_SMS_SIGN_NAME", ""),
            aliyun_sms_template_code=os.getenv("ALIYUN_SMS_TEMPLATE_CODE", ""),
        )

    @classmethod
    def load(cls) -> "Config":
        """Load configuration from environment."""
        return cls()


config = Config.load()
