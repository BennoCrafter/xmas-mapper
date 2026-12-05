import asyncio
import json

import govee_strip
from govee_strip import BridgeClient, scan


async def fake_bridge(reader, writer):
    """Speaks ble_bridge.py's protocol; echoes every write back as a notification."""
    msg = json.loads(await reader.readline())
    if "scan" in msg:
        writer.write(b'{"ok": [{"name": "H6871", "address": "AA", "rssi": -50}]}\n')
    elif msg["connect"] == "missing":
        writer.write(b'{"error": "no such light"}\n')
    else:
        writer.write(b'{"ok": 244}\n')
        while line := await reader.readline():
            writer.write(json.dumps({"notify": json.loads(line)["write"]}).encode() + b"\n")
    writer.close()


async def roundtrip():
    server = await asyncio.start_server(fake_bridge, "127.0.0.1", 0)
    govee_strip.BRIDGE = "127.0.0.1:%d" % server.sockets[0].getsockname()[1]

    assert await scan() == [{"name": "H6871", "address": "AA", "rssi": -50}]

    client, got = BridgeClient("6871"), asyncio.Queue()
    await client.connect()
    await client.start_notify(None, lambda _, data: got.put_nowait(bytes(data)))
    assert client.is_connected and client.max_write == 244
    await client.write_gatt_char(None, b"\xe7\x01")
    assert await asyncio.wait_for(got.get(), 1) == b"\xe7\x01"
    await client.disconnect()
    assert not client.is_connected

    try:
        await BridgeClient("missing").connect()
        raise AssertionError("expected ConnectionError")
    except ConnectionError as e:
        assert "no such light" in str(e)
    server.close()


def test_bridge_client():
    asyncio.run(roundtrip())
