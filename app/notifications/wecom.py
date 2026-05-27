

"""WeChat Work (企业微信) robot notification.

Sends Markdown-formatted call summaries to a WeCom group via webhook.
"""

import json
from typing import Optional

import httpx
import structlog

logger = structlog.get_logger(__name__)


class WeComNotifier :
    """Send notifications via WeChat Work robot webhook."""

    def __init__(self, webhook_url: str):
        """Initialize with webhook URL.

        Args:
            webhook_url: Full webhook URL from WeCom robot config.
        """
        self._webhook_url = webhook_url

    async def send_call_summary(
        self,
        merchant_name: str,
        caller_number: str,
        call_duration_seconds: int,
        call_summary: str,
        ai_response_summary: str,
        call_time: Optional[str] = None,
    ) -> bool:
        """Send a call summary notification to WeCom.

        Args:
            merchant_name: Name of the merchant (store).
            caller_number: Customer phone number.
            call_duration_seconds: Duration of the call.
            call_summary: Summary of customer inquiry.
            ai_response_summary: Summary of AI response.
            call_time: ISO timestamp of the call.

        Returns:
            True if sent successfully, False otherwise.
        """
        if not self._webhook_url:
            logger.warning("wecom_webhook_not_configured")
            return False

        duration_min = call_duration_seconds // 60
        duration_sec = call_duration_seconds % 60

        markdown_content = f"""#  来电通知
> 商家: <font color="info">{merchant_name}</font>
> 客户号码: {caller_number}
> 通话时长: {duration_min}分{duration_sec}秒

** 客户需求 **
{call_summary}

**AI 回复 **
{ai_response_summary}
"""

        payload = {
            "msgtype": "markdown",
            "markdown": {
                "content": markdown_content,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    self._webhook_url,
                    json=payload,
                )
                response.raise_for_status()
                result = response.json()
                if result.get("errcode") == 0:
                    logger.info(
                        "wecom_notification_sent",
                        merchant=merchant_name,
                        caller=caller_number,
                    )
                    return True
                else:
                    logger.error(
                        "wecom_notification_failed",
                        errcode=result.get("errcode"),
                        errmsg=result.get("errmsg"),
                    )
                    return False
        except Exception as e:
            logger.error("wecom_send_error", error=str(e))
            return False
