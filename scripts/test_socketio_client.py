import socketio
import time

sio = socketio.Client()

events_received = []

@sio.event
def connect():
    print("[SocketIO] Connected successfully via polling!")
    events_received.append("connect")

@sio.event
def disconnect():
    print("[SocketIO] Disconnected")
    events_received.append("disconnect")

@sio.on("*")
def catch_all(event, data):
    print(f"[SocketIO] Received event '{event}': {str(data)[:100]}")
    events_received.append(event)

try:
    sio.connect("http://localhost:4000", transports=['polling'], wait_timeout=10)
    print("Connection handshake completed.")
    time.sleep(2)
    sio.disconnect()
    print(f"Total events received: {len(events_received)}")
    print("Socket.IO polling test PASSED!")
except Exception as e:
    print(f"Socket.IO connection failed: {e}")
