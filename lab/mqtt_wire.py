"""Bounded codec for the clean-session MQTT 3.1.1/QoS 0 lab endpoint."""

import struct

MAX_PACKET = 8192


class ProtocolError(ValueError):
    pass


def text(value):
    raw = value.encode("utf-8")
    return struct.pack("!H", len(raw)) + raw


def packet(header, body=b""):
    n = len(body)
    length = bytearray()
    while True:
        n, digit = divmod(n, 128)
        length.append(digit | (0x80 if n else 0))
        if not n:
            return bytes([header]) + length + body


async def read_packet(reader):
    header = (await reader.readexactly(1))[0]
    size = 0
    for multiplier in (1, 128):
        byte = (await reader.readexactly(1))[0]
        size += (byte & 127) * multiplier
        if size > MAX_PACKET:
            break
        if byte < 128:
            return header, await reader.readexactly(size)
    raise ProtocolError("packet exceeds laboratory limit")


class Fields:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, n):
        if self.pos + n > len(self.data):
            raise ProtocolError("missing field")
        result = self.data[self.pos:self.pos + n]
        self.pos += n
        return result

    def uint16(self):
        return int.from_bytes(self.take(2), "big")

    def ident(self):
        value = self.take(2)
        if value == b"\0\0":
            raise ProtocolError("zero packet identifier")
        return value

    def string(self):
        n = self.uint16()
        if n > 256:
            raise ProtocolError("field exceeds laboratory limit")
        value = self.take(n).decode("utf-8")
        if not all(c.isprintable() for c in value):
            raise ProtocolError("unexpected control character")
        return value

    def remaining(self):
        return len(self.data) - self.pos


def connect_fields(body):
    f = Fields(body)
    if f.string() != "MQTT" or f.take(2) != b"\x04\x02":
        raise ProtocolError("requires MQTT 3.1.1 clean session, no will or credentials")
    keepalive, label = f.uint16(), f.string()
    if f.remaining() or len(label) > 64:
        raise ProtocolError("unsupported CONNECT")
    return label, keepalive


def subscriptions(body, unsubscribe=False):
    f = Fields(body)
    mid, items = f.ident(), []
    while f.remaining():
        name = f.string()
        qos = 0 if unsubscribe else f.take(1)[0]
        if not name or qos > 2 or len(items) >= 8:
            raise ProtocolError("unsupported topic list")
        items.append((name, qos))
    if not items:
        raise ProtocolError("empty topic list")
    return mid, items
