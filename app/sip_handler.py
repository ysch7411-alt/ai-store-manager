"""SIP call handler with merchant identification and AI integration.

Extends the original sip-to-ai call handling with merchant-aware routing.
"""

import asyncio
from typing import Optional, TYPE_CHECKING

import structlog

from app.config import config
from app.merchant.models import Merchant
from app.merchant.repository import MerchantRepository
from app.merchant.router import MerchantRouter
from app.merchant.knowledge_base import build_system_prompt as build_merchant_prompt

logger = structlog.get_logger(__name__)

# Global repository and router instances
_repository: Optional[MerchantRepository] = None
_router: Optional[MerchantRouter] = None


async def init_merchant_module() -> MerchantRepository:
    """Initialize merchant repository and router.

    Returns:
        Connected MerchantRepository.
    """
    global _repository, _router

    _repository = MerchantRepository(
        database_url = config.database.url,
        pool_min = config.database.pool_min,
        pool_max = config.database.pool_max,
    )
    await _repository.connect()
    _router = MerchantRouter(_repository)

    logger.info("merchant_module_initialized")
    return _repository


async def shutdown_merchant_module() -> None:
    """Shut down merchant module gracefully."""
    global _repository
    if _repository:
        await _repository.close()
        _repository = None
        logger.info("merchant_module_shutdown")


async def identify_merchant(sip_headers: dict) -> Optional[Merchant]:
    """Identify merchant from SIP INVITE headers.

    Args:
        sip_headers: Parsed SIP headers from the INVITE.

    Returns:
        Matching Merchant or None.
    """
    if _router is None:
        logger.warning("merchant_router_not_initialized")
        return None
    return await _router.identify_from_sip(sip_headers)


def get_system_prompt(merchant: Optional[Merchant] = None) -> str:
    """Build the system prompt for the AI agent.

    If a merchant is identified, uses the merchant - specific template.
    Otherwise falls back to the default prompt.

    Args:
        merchant: Identified merchant, or None for default.

    Returns:
        Complete system prompt string.
    """
    from pathlib import Path

    if merchant:
        return build_merchant_prompt(merchant)

    # Load default prompt
    default_path = Path(__file__).resolve().parent.parent / "prompts " / "default.yaml"
    try:
        import yaml
        with open(default_path, "r", encoding = "utf-8 ") as f:
            data = yaml.safe_load(f)
        return data.get("system_prompt", "你是一个智能电话助理。")
    except Exception as e:
        logger.error("default_prompt_load_failed", error = str(e))
        return "你是一个智能电话助理，请友好地回答客户问题。"


def get_greeting(merchant: Optional[Merchant] = None) -> Optional[str]:
    """Get the greeting text for a merchant.

    Args:
        merchant: Identified merchant.

    Returns:
        Greeting string, or None if using default.
    """
    if merchant is None:
        return "您好，请问有什么可以帮您？"

    try:
        return merchant.greeting_template.replace("{name}", merchant.name)
    except Exception:
        return f"您好，欢迎致电{merchant.name}，请问有什么可以帮您？"
