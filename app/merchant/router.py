"""MerchantRouter — identifies which merchant a call is for.

Parses SIP headers (Diversion, History-Info) to extract the original
called number after call forwarding, then looks up the matching merchant.
"""

import re
from typing import Optional

import structlog

from app.merchant.models import Merchant
from app.merchant.repository import MerchantRepository

logger = structlog.get_logger(__name__)

# Regex to extract phone number from sip: or tel: URI
SIP_URI_PATTERN = re.compile(r"(?:sip|tel):([+\d]+)")


class MerchantNotFoundError(Exception):
    """Raised when no merchant matches the extracted phone number."""
    pass


class MerchantRouter:
    """Identifies merchant from SIP call forwarding headers.

    Call forwarding chains inject Diversion or History-Info headers
    containing the original called number. This router extracts that
    number and queries the database for the matching merchant.
    """

    def __init__(self, repository: MerchantRepository):
        """Initialize router with a repository.

        Args:
            repository: Connected MerchantRepository instance.
        """
        self._repo = repository

    async def identify_from_sip(self, sip_headers: dict) -> Optional[Merchant]:
        """Identify merchant from SIP INVITE headers.

        Priority:
        1. Diversion header — extracts original called number.
        2. History-Info header — extracts first URI.
        3. Returns None if neither contains a valid number.

        Args:
            sip_headers: Parsed SIP headers dict from the INVITE.

        Returns:
            Matching Merchant, or None if not found.
        """
        phone = self._extract_from_diversion(sip_headers)
        if not phone:
            phone = self._extract_from_history_info(sip_headers)

        if not phone:
            logger.warning("no_diversion_or_history_info", sip_headers_keys=list(sip_headers.keys()))
            return None

        logger.info("merchant_lookup", extracted_phone=phone)

        try:
            merchant = await self._repo.get_by_phone(phone)
            if merchant:
                logger.info(
                    "merchant_identified",
                    merchant_id=merchant.id,
                    merchant_name=merchant.name,
                    category=merchant.category,
                )
                return merchant
            else:
                logger.warning("merchant_not_found", phone=phone)
                return None
        except Exception as e:
            logger.error("merchant_lookup_error", phone=phone, error=str(e))
            return None

    def _extract_from_diversion(self, sip_headers: dict) -> Optional[str]:
        """Extract phone number from Diversion header.

        The Diversion header usually looks like:
        Diversion: <sip:+8613800138000@domain>;reason=unconditional

        Args:
            sip_headers: Parsed SIP headers dict.

        Returns:
            Extracted phone number, or None.
        """
        diversion = sip_headers.get("Diversion")
        if not diversion:
            return None

        # diversion may be a list or a single string
        if isinstance(diversion, list):
            diversion = diversion[0]

        if isinstance(diversion, dict):
            diversion = diversion.get("value", "")

        diversion = str(diversion)
        match = SIP_URI_PATTERN.search(diversion)
        if match:
            number = match.group(1)
            logger.debug("phone_from_diversion", phone=number, raw=diversion[:80])
            return number
        return None

    def _extract_from_history_info(self, sip_headers: dict) -> Optional[str]:
        """Extract phone number from History-Info header.

        History-Info contains a chain of URIs showing the call path.
        We extract the first URI.

        Args:
            sip_headers: Parsed SIP headers dict.

        Returns:
            Extracted phone number, or None.
        """
        history_info = sip_headers.get("History-Info")
        if not history_info:
            return None

        if isinstance(history_info, list):
            history_info = history_info[0]

        if isinstance(history_info, dict):
            history_info = history_info.get("value", "")

        history_info = str(history_info)
        match = SIP_URI_PATTERN.search(history_info)
        if match:
            number = match.group(1)
            logger.debug("phone_from_history_info", phone=number)
            return number
        return None
