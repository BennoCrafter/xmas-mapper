"""
Bluetooth for xmas-mapper in Docker on a Mac, where containers have no Bluetooth.

Runs natively on the host. The container uses it when XMAS_BLE_BRIDGE=host.docker.internal:8765
(see BridgeClient in govee_strip.py). One TCP connection is one BLE connection, JSON lines:

  -> {"scan": seconds}                    <- {"ok": [{"name", "address", "rssi"}, ...]}
  -> {"connect": name, "address": addr}   <- {"ok": max_write}, then {"notify": hex} as they arrive
  -> {"write": hex}
  <- {"error": message} on failure

  pip install bleak
  python src/ble_bridge.py [--host 127.0.0.1] [--port 8765]

macOS asks once whether Python may use Bluetooth; it must run in the GUI session (a LaunchAgent,
not over SSH) for that.
"""

import argparse
import asyncio
import json

from bleak import BleakClient, BleakScanner

# same as govee_strip.py, which needs cryptography etc. this file does not
NOTIFY_UUID = "00010203-0405-0607-0809-0a0b0c0d2b10"
WRITE_UUID = "00010203-0405-0607-0809-0a0b0c0d2b11"


def send(writer, **msg):
    writer.write(json.dumps(msg).encode() + b"\n")


async def handle(reader, writer):
    client = None
    try:
        msg = json.loads(await reader.readline())
        if "scan" in msg:
            found = (await BleakScanner.discover(timeout=msg["scan"], return_adv=True)).values()
            send(writer, ok=[dict(name=ad.local_name, address=d.address, rssi=ad.rssi) for d, ad in found if ad.local_name])
            return
        name = msg["connect"]
        target = msg.get("address") or await BleakScanner.find_device_by_filter(
            lambda d, ad: name.lower() in (ad.local_name or d.name or "").lower(), timeout=10
        )
        if not target:
            send(writer, error=f"No Bluetooth device with '{name}' in its name. Is the Govee app closed?")
            return
        client = BleakClient(target, disconnected_callback=lambda _: writer.close())
        await client.connect()
        send(writer, ok=client.services.get_characteristic(WRITE_UUID).max_write_without_response_size)
        # writes are handled only after this, so no reply to them can be missed
        await client.start_notify(NOTIFY_UUID, lambda _, data: send(writer, notify=data.hex()))
        while line := await reader.readline():
            await client.write_gatt_char(WRITE_UUID, bytes.fromhex(json.loads(line)["write"]), response=False)
    except Exception as e:
        send(writer, error=str(e) or type(e).__name__)
    finally:
        if client and client.is_connected:
            await client.disconnect()
        writer.close()


async def main():
    ap = argparse.ArgumentParser(description="Bluetooth bridge for xmas-mapper running in Docker.")
    ap.add_argument("--host", default="127.0.0.1", help="OrbStack's host.docker.internal reaches 127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    server = await asyncio.start_server(handle, args.host, args.port)
    print(f"BLE bridge on {args.host}:{args.port}", flush=True)
    await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
