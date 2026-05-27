"""Builds the AI system prompt for a specific merchant.

Reads a YAML template and fills in merchant-specific fields.
"""

from pathlib import Path
from typing import Optional

import structlog
import yaml

from app.merchant.models import Merchant

logger = structlog.get_logger(__name__)


class KnowledgeBase:
    """Builds system prompts from merchant data and YAML templates."""

    def __init__(self, prompts_dir: Optional[str] = None):
        if prompts_dir:
            self._prompts_dir = Path(prompts_dir)
        else:
            self._prompts_dir = Path(__file__).resolve().parent.parent.parent / "prompts"

    def build_system_prompt(self, merchant: Merchant) -> str:
        """Build a complete system prompt for the given merchant."""
        template_path = self._prompts_dir / "merchant_template.yaml"

        if not template_path.exists():
            logger.error("merchant_template_not_found", path=str(template_path))
            return self._fallback_prompt(merchant)

        try:
            with open(template_path, "r", encoding="utf-8") as f:
                template = yaml.safe_load(f)
        except Exception as e:
            logger.error("template_load_error", error=str(e))
            return self._fallback_prompt(merchant)

        if not isinstance(template, dict):
            logger.error("invalid_template_format")
            return self._fallback_prompt(merchant)

        base_prompt = template.get("system_prompt", "")
        sop_sections = template.get("sop_sections", {})
        category_sop = sop_sections.get(merchant.category, "")
        default_sop = sop_sections.get("default", "")
        sop_text = category_sop or default_sop

        prompt = base_prompt
        replacements = {
            "{name}": merchant.name,
            "{category}": merchant.category,
            "{business_hours}": merchant.business_hours,
            "{address}": merchant.address,
            "{parking_info}": merchant.parking_info,
            "{menu_or_services}": merchant.menu_or_services,
            "{booking_rules}": merchant.booking_rules,
            "{special_notes}": merchant.special_notes,
            "{sop}": sop_text,
        }

        for placeholder, value in replacements.items():
            prompt = prompt.replace(placeholder, str(value))

        logger.info(
            "system_prompt_built",
            merchant=merchant.name,
            category=merchant.category,
            prompt_length=len(prompt),
        )
        return prompt

    def _fallback_prompt(self, merchant: Merchant) -> str:
        greeting = merchant.greeting_template.replace("{name}", merchant.name)
        return f"""你是谁是{merchant.name}的智能电话助理。
行业：{merchant.category}
营业时间：{merchant.business_hours}
地址：{merchant.address}

{greeting}

请友好、专业地回答顾客的问题。如果不知道答案，礼貌地说需要向店主确认后回复。"""


def build_system_prompt(merchant: Merchant, prompts_dir: Optional[str] = None) -> str:
    """Convenience function."""
    kb = KnowledgeBase(prompts_dir)
    return kb.build_system_prompt(merchant)
