import socket
from datetime import datetime

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("0.0.0.0", 5005))
print("Waiting for UDP packets on port 5005...")

while True:
    data, addr = sock.recvfrom(1024)
    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    print(f"[{ts}] From {addr[0]}:{addr[1]} -> {data.decode('utf-8', errors='replace')}")
