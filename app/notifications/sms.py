
"""AliCloud SMS notification (stub).

Reserved for future implementation.
"""

import structlog

logger = structlog.get_logger(__name__)


async def send_booking_sms(
    phone_number: str,
    merchant_name: str,
    booking_details: str,
    access_key: str = "",
    secret: str = "",
    sign_name: str = "",
    template_code: str = "",
) -> bool:
    """Send booking confirmation SMS (stub).

    Args:
        phone_number: Recipient phone number.
        merchant_name: Name of the merchant.
        booking_details: Booking details to include.
        access_key: AliCloud Access Key ID.
        secret: AliCloud Access Key Secret.
        sign_name: SMS signature.
        template_code: SMS template code.

    Returns:
        True if sent, False otherwise (always False in stub).
    """
    if not access_key or not secret:
        logger.info("sms_not_configured", phone=phone_number)
        return False

    logger.info(
        "sms_stub_called",
        phone=phone_number,
        merchant=merchant_name,
    )

    # TODO: Implement actual AliCloud SMS SDK integration
    return False
