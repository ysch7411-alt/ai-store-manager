"""
Unit tests for MerchantRouter — SIP header parsing.

Run: python -m pytest scripts/test_merchant_router.py -v
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.merchant.models import Merchant
from app.merchant.router import MerchantRouter
from app.merchant.repository import MerchantRepository


# Test merchant fixture
@pytest.fixture
def test_merchant():
    return Merchant(
        id=1,
        name='老易火锅',
        phone_number='+8613800138001',
        category='餐饮',
    )


@pytest.fixture
def mock_repo(test_merchant):
    repo = MagicMock(spec=MerchantRepository)
    repo.get_by_phone = AsyncMock(return_value=test_merchant)
    return repo


@pytest.fixture
def mock_repo_not_found():
    repo = MagicMock(spec=MerchantRepository)
    repo.get_by_phone = AsyncMock(return_value=None)
    return repo


class TestDiversionParsing:
    """Test Diversion header extraction."""

    async def test_diversion_sip_uri(self, mock_repo):
        """Diversion: <sip:+8613800138001@domain> should match."""
        router = MerchantRouter(mock_repo)
        headers = {
            'Diversion': '<sip:+8613800138001@pbx.example.com>;reason=unconditional'
        }
        result = await router.identify_from_sip(headers)
        assert result is not None
        assert result.id == 1
        assert result.name == '老易火锅'

    async def test_diversion_tel_uri(self, mock_repo):
        """Diversion: <tel:+8613800138001> should match."""
        router = MerchantRouter(mock_repo)
        headers = {
            'Diversion': '<tel:+8613800138001>;reason=no-answer'
        }
        result = await router.identify_from_sip(headers)
        assert result is not None

    async def test_diversion_no_match(self, mock_repo_not_found):
        """Unknown phone should return None."""
        router = MerchantRouter(mock_repo_not_found)
        headers = {
            'Diversion': '<sip:+8613900000000@domain>;reason=unconditional'
        }
        result = await router.identify_from_sip(headers)
        assert result is None


class TestHistoryInfoParsing:
    """Test History-Info header extraction."""

    async def test_history_info_fallback(self, mock_repo):
        """When no Diversion, should try History-Info."""
        router = MerchantRouter(mock_repo)
        headers = {
            'History-Info': '<sip:+8613800138001@domain>;index=1'
        }
        result = await router.identify_from_sip(headers)
        assert result is not None
        assert result.name == '老易火锅'


class TestNoMerchant:
    """Test when no merchant matches."""

    async def test_no_headers(self, mock_repo_not_found):
        """Empty headers should return None."""
        router = MerchantRouter(mock_repo_not_found)
        result = await router.identify_from_sip({})
        assert result is None

    async def test_irrelevant_headers(self, mock_repo_not_found):
        """Headers without phone info should return None."""
        router = MerchantRouter(mock_repo_not_found)
        headers = {'From': '<sip:caller@domain>', 'To': '<sip:called@domain>'}
        result = await router.identify_from_sip(headers)
        assert result is None


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
