"""Tests for the lock entity."""

from base64 import b64decode
from unittest.mock import AsyncMock, Mock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.tuya_local.const import (
    CONF_DEVICE_ID,
    CONF_PROTOCOL_VERSION,
    CONF_TYPE,
    DOMAIN,
)
from custom_components.tuya_local.lock import TuyaLocalLock, async_setup_entry


@pytest.mark.asyncio
async def test_init_entry(hass):
    """Test the initialisation."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_TYPE: "goldair_gpph_heater",
            CONF_DEVICE_ID: "dummy",
            CONF_PROTOCOL_VERSION: "auto",
        },
    )
    # although async, the async_add_entities function passed to
    # async_setup_entry is called truly asynchronously. If we use
    # AsyncMock, it expects us to await the result.
    m_add_entities = Mock()
    m_device = AsyncMock()

    hass.data[DOMAIN] = {}
    hass.data[DOMAIN]["dummy"] = {}
    hass.data[DOMAIN]["dummy"]["device"] = m_device

    await async_setup_entry(hass, entry, m_add_entities)
    assert type(hass.data[DOMAIN]["dummy"]["lock_child_lock"]) is TuyaLocalLock
    m_add_entities.assert_called_once()


@pytest.mark.asyncio
async def test_init_entry_fails_if_device_has_no_lock(hass):
    """Test initialisation when device has no matching entity"""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_TYPE: "smartplugv1",
            CONF_DEVICE_ID: "dummy",
            CONF_PROTOCOL_VERSION: "auto",
        },
    )
    # although async, the async_add_entities function passed to
    # async_setup_entry is called truly asynchronously. If we use
    # AsyncMock, it expects us to await the result.
    m_add_entities = Mock()
    m_device = AsyncMock()

    hass.data[DOMAIN] = {}
    hass.data[DOMAIN]["dummy"] = {}
    hass.data[DOMAIN]["dummy"]["device"] = m_device
    try:
        await async_setup_entry(hass, entry, m_add_entities)
        assert False
    except ValueError:
        pass
    m_add_entities.assert_not_called()


@pytest.mark.asyncio
async def test_init_entry_fails_if_config_is_missing(hass):
    """Test initialisation when device has no matching entity"""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_TYPE: "non_existing",
            CONF_DEVICE_ID: "dummy",
            CONF_PROTOCOL_VERSION: "auto",
        },
    )
    # although async, the async_add_entities function passed to
    # async_setup_entry is called truly asynchronously. If we use
    # AsyncMock, it expects us to await the result.
    m_add_entities = Mock()
    m_device = AsyncMock()

    hass.data[DOMAIN] = {}
    hass.data[DOMAIN]["dummy"] = {}
    hass.data[DOMAIN]["dummy"]["device"] = m_device
    try:
        await async_setup_entry(hass, entry, m_add_entities)
        assert False
    except ValueError:
        pass
    m_add_entities.assert_not_called()


def _code_lock():
    """Create a lock entity that supports unlocking with a random code."""
    from custom_components.tuya_local.helpers.device_config import get_config

    device = AsyncMock()
    device.get_property = Mock(return_value=None)
    config = next(
        e for e in get_config("tuya_v1_lock").all_entities() if e.entity == "lock"
    )
    return TuyaLocalLock(device, config), device


def test_code_set_msg_marks_code_valid():
    """The set code message must flag the code as valid."""
    lock, _ = _code_lock()
    msg = b64decode(lock.build_code_set_msg("12345678"))
    assert len(msg) == 21
    assert msg[0] == 0x01  # valid
    assert int.from_bytes(msg[1:3], "big") == 7  # member
    start = int.from_bytes(msg[3:7], "big")
    end = int.from_bytes(msg[7:11], "big")
    assert start < end
    assert int.from_bytes(msg[11:13], "big") == 1  # usable times
    assert msg[13:] == b"12345678"


@pytest.mark.asyncio
async def test_unlock_sets_code_before_using_it():
    """Unlock sets the code first, in a separate message, then uses it."""
    lock, device = _code_lock()
    with patch("custom_components.tuya_local.lock.asyncio.sleep") as m_sleep:
        await lock.async_unlock()

    m_sleep.assert_awaited_once()
    assert device.async_set_properties.await_count == 2
    first = device.async_set_properties.await_args_list[0].args[0]
    second = device.async_set_properties.await_args_list[1].args[0]
    assert list(first) == ["60"]
    assert list(second) == ["61"]
    setting = b64decode(first["60"])
    unlock = b64decode(second["61"])
    assert unlock[0] == 0x01  # unlock action
    assert unlock[1:3] == setting[1:3]  # same member
    assert unlock[3:11] == setting[13:]  # same code
    # the lock dp (manual_lock) only locks, so must not be used to unlock
    assert "46" not in first and "46" not in second


@pytest.mark.asyncio
async def test_lock_uses_lock_dp():
    """Locking still uses the lock dp when available."""
    lock, device = _code_lock()
    await lock.async_lock()
    device.async_set_properties.assert_awaited_once_with({"46": True})
