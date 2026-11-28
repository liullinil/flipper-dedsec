"""Flipper's stock, paired BLE serial service and the storage/update RPC calls it supports.

Wire definitions: flipperdevices/flipperzero-protobuf (flipper, storage and system.proto).
The radio reports fresh receive credit as a big-endian uint32 once its buffer empties.
"""
import asyncio
import hashlib
import threading

from .paired_ble import protected_characteristic

TX = "19ed82ae-ed21-4c9d-4145-228e61fe0000"
RX = "19ed82ae-ed21-4c9d-4145-228e62fe0000"
FLOW = "19ed82ae-ed21-4c9d-4145-228e63fe0000"
STORAGE_WRITE, STORAGE_MKDIR, STORAGE_MD5, MD5_RESPONSE = 11, 13, 14, 15
SYSTEM_REBOOT, SYSTEM_UPDATE, UPDATE_RESPONSE = 31, 41, 46
EMPTY = 4
ALREADY_EXISTS, MISSING = 6, 7
TIMEOUT = 40
# The script sender, firmware installers and EXE restart share device ownership.
device_operation = threading.Lock()
UPDATE_ERRORS = {
    1: "invalid manifest path", 2: "missing manifest folder", 3: "invalid manifest",
    4: "missing updater", 5: "updater CRC mismatch", 6: "cannot save manifest pointer",
    # Firmware 1.5.1 returns update_operation.h's enum directly (includes a
    # separate pointer verification failure since the original protobuf enum).
    7: "cannot verify manifest pointer", 8: "wrong hardware target",
    9: "outdated manifest", 10: "internal storage full",
}


def varint(n):
    data = bytearray()
    while n >= 128:
        data.append(128 | (n & 127))
        n >>= 7
    data.append(n)
    return bytes(data)


def number(field, n):
    return varint(field << 3) + varint(n)


def blob(field, data):
    return varint(field << 3 | 2) + varint(len(data)) + data


def request_frame(command_id, kind, payload, more=False):
    body = number(1, command_id) + (number(3, 1) if more else b"") + blob(kind, payload)
    return varint(len(body)) + body


def read_number(data, offset=0):
    value = 0
    for shift in range(0, 70, 7):
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, offset
    raise ValueError("Invalid RPC integer")


def fields(data):
    result = {}
    pos = 0
    while pos < len(data):
        key, pos = read_number(data, pos)
        wire = key & 7
        if wire == 0:
            value, pos = read_number(data, pos)
        elif wire == 2:
            size, pos = read_number(data, pos)
            if size > len(data) - pos:
                raise ValueError("Truncated RPC field")
            value = bytes(data[pos:pos + size])
            pos += size
        else:
            raise ValueError("Unexpected RPC field type")
        result[key >> 3] = value
    return result


class FirmwareRpc:
    def __init__(self, client):
        self.client = client
        self.command_id = 0
        self.buffer = bytearray()
        self.responses = asyncio.Queue()
        self.credit_event = asyncio.Event()
        self.credit = 0

    async def start(self):
        self.rx = protected_characteristic(self.client, RX)
        tx = protected_characteristic(self.client, TX)
        flow = protected_characteristic(self.client, FLOW)
        await self.client.start_notify(tx, self._received)
        await self.client.start_notify(flow, self._credit)
        self._credit(None, await self.client.read_gatt_char(flow, use_cached=False))
        self.packet_size = min(self.rx.max_write_without_response_size, 243)

    def _credit(self, _, data):
        if len(data) == 4:
            self.credit = int.from_bytes(data, "big")
            if self.credit:
                self.credit_event.set()

    def _received(self, _, data):
        self.buffer.extend(data)
        try:
            while self.buffer:
                try:
                    size, start = read_number(self.buffer)
                except IndexError:
                    return  # a partial length prefix
                if size > 65536:
                    raise ValueError("Oversized RPC response")
                if len(self.buffer) < start + size:
                    return
                response = fields(self.buffer[start:start + size])
                del self.buffer[:start + size]
                if response.get(1) == self.command_id:
                    self.responses.put_nowait(response)
        except (ValueError, IndexError) as exc:
            self.buffer.clear()
            self.responses.put_nowait(exc)

    async def _send(self, kind, payload, more=False):
        message = request_frame(self.command_id, kind, payload, more)
        offset = 0
        while offset < len(message):
            if not self.credit:
                self.credit_event.clear()
                await asyncio.wait_for(self.credit_event.wait(), TIMEOUT)
            count = min(self.credit, self.packet_size, len(message) - offset)
            self.credit -= count  # debit before await: the device may refill during the write
            await asyncio.wait_for(self.client.write_gatt_char(
                self.rx, message[offset:offset + count], response=False), TIMEOUT)
            offset += count

    async def _next_response(self):
        return await asyncio.wait_for(self.responses.get(), TIMEOUT)

    def _payload(self, response, kind, allowed=()):
        if isinstance(response, Exception):
            raise response
        status = response.get(2, 0)
        if status in allowed:
            return None
        if kind == UPDATE_RESPONSE and kind in response:
            code = fields(response[kind]).get(1, 0)
            if code:
                raise ValueError(f"Firmware updater refused the manifest: "
                                 f"{UPDATE_ERRORS.get(code, 'device error')} (code {code})")
        if status or kind not in response:
            raise ValueError(f"Flipper rejected RPC {self.command_id} (status {status})")
        return fields(response[kind])

    async def _response(self, kind, allowed=()):
        return self._payload(await self._next_response(), kind, allowed)

    async def properties(self, command, reply):
        self.command_id += 1
        await self._send(command, b"")
        values = {}
        while True:
            response = await self._next_response()
            pair = self._payload(response, reply)
            values[pair[1].decode()] = pair.get(2, b"").decode()
            if not response.get(3):
                return values

    async def loader_busy(self):
        self.command_id += 1
        await self._send(17, b"")
        return bool((await self._response(18)).get(1, 0))

    async def mkdir(self, path):
        self.command_id += 1
        await self._send(STORAGE_MKDIR, blob(1, path.encode()))
        await self._response(EMPTY, (ALREADY_EXISTS,))

    async def md5(self, path):
        self.command_id += 1
        await self._send(STORAGE_MD5, blob(1, path.encode()))
        result = await self._response(MD5_RESPONSE, (MISSING,))
        return result[1].decode("ascii").lower() if result is not None else None

    async def write_verified(self, path, data, progress):
        checksum = hashlib.md5(data).hexdigest()  # built-in storage integrity RPC
        if await self.md5(path) == checksum:
            progress(len(data))
            return
        self.command_id += 1
        path_field = blob(1, path.encode())
        for pos in range(0, len(data), 512):
            piece = data[pos:pos + 512]
            end = pos + len(piece)
            if not self.responses.empty():
                await self._response(EMPTY)  # the device can reject a partial write
                raise ValueError("Unexpected acknowledgement before the file was complete")
            await self._send(STORAGE_WRITE, path_field + blob(2, blob(4, piece)), end < len(data))
            progress(end)
        await self._response(EMPTY)
        if await self.md5(path) != checksum:
            raise ValueError(f"SD checksum mismatch for {path.rsplit('/', 1)[-1]}")

    async def start_update(self, path, on_prepared=None):
        self.command_id += 1
        await self._send(SYSTEM_UPDATE, blob(1, path.encode()))
        await self._response(UPDATE_RESPONSE)
        if on_prepared is not None:
            on_prepared()
        self.command_id += 1
        await self._send(SYSTEM_REBOOT, number(1, 2))  # UPDATE, no reply before reboot
