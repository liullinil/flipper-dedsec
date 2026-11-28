"""Use the user's PIN-authenticated Windows Bluetooth bonds for Flipper GATT traffic."""
import sys

from bleak import BleakScanner


async def authenticated_bond(address):
    if sys.version_info >= (3, 12):
        from winrt.windows.devices.bluetooth import BluetoothLEDevice
        from winrt.windows.devices.enumeration import DevicePairingProtectionLevel
    else:
        from bleak_winrt.windows.devices.bluetooth import BluetoothLEDevice
        from bleak_winrt.windows.devices.enumeration import DevicePairingProtectionLevel

    native = await BluetoothLEDevice.from_bluetooth_address_async(int(address.replace(":", ""), 16))
    if native is None:
        return False
    try:
        pairing = native.device_information.pairing
        return bool(pairing.is_paired and pairing.protection_level ==
                    DevicePairingProtectionLevel.ENCRYPTION_AND_AUTHENTICATION)
    finally:
        native.close()


async def paired_devices(match, timeout=5):
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    devices = []
    for device, advert in found.values():
        if not match(device, advert):
            continue
        if await authenticated_bond(device.address):
            devices.append(device)
    return devices


def protected_characteristic(client, uuid):
    # A cached bond and a public address are insufficient to authenticate a live
    # peer. Require Windows to use that bond before reading/writing/subscribing.
    if sys.version_info >= (3, 12):
        from winrt.windows.devices.bluetooth.genericattributeprofile import GattProtectionLevel
    else:
        from bleak_winrt.windows.devices.bluetooth.genericattributeprofile import GattProtectionLevel

    char = client.services.get_characteristic(uuid)
    if char is None:
        raise ValueError(f"Missing Flipper characteristic {uuid}")
    char.obj.protection_level = GattProtectionLevel.ENCRYPTION_AND_AUTHENTICATION_REQUIRED
    return char
