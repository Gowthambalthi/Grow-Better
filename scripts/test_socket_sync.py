import socketio
import time

sio = socketio.Client()

@sio.event
def connect():
    print("Connected to server!")
    sio.emit("subscribe", {"symbol": "ACE"})
    sio.emit("subscribe", {"symbol": "NIFTY 50"})

@sio.event
def disconnect():
    print("Disconnected!")

@sio.on("*")
def catch_all(event, data):
    print(f"CATCH ALL EVENT: {event}, data type: {type(data)}")
    if isinstance(data, list):
        print(f"  List of {len(data)} items")
    elif isinstance(data, dict):
        print(f"  Dict: {data.get('tradingsymbol')}: price={data.get('last_price')}")

try:
    sio.connect("http://localhost:4000")
    time.sleep(3)
    sio.disconnect()
except Exception as e:
    print("Error:", e)
