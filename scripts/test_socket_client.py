import asyncio
import socketio

sio = socketio.AsyncClient()

received_ticks = []

@sio.event
async def connect():
    print("Socket.IO connected successfully!")
    await sio.emit("subscribe", {"symbols": ["ACE", "AEROFLEX", "NIFTY 50", "GIFT NIFTY"]})

@sio.event
async def disconnect():
    print("Socket.IO disconnected")

@sio.on("shared-tick")
async def on_tick(data):
    sym = data.get("tradingsymbol") or data.get("symbol")
    p = data.get("last_price")
    chg = data.get("changePercent")
    print(f"Received tick: {sym} -> ₹{p} ({chg}%)")
    received_ticks.append(sym)

@sio.on("shared-ticks")
async def on_batch(data):
    print(f"Received batch of {len(data)} ticks: {[d.get('tradingsymbol') for d in data[:5]]}...")

async def main():
    try:
        await sio.connect("http://localhost:4000")
        await asyncio.sleep(3.0)
        await sio.disconnect()
    except Exception as e:
        print("Error:", e)

if __name__ == "__main__":
    asyncio.run(main())
