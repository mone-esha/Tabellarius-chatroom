import os
import socket
import threading

from config import TCP_HOST, TCP_PORT
from database.db import init_db
from server.handler import handle_client

def main():
    init_db()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        if os.name!="nt":
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((TCP_HOST, TCP_PORT))
        server.listen()
        server.settimeout(1)
        print(f"Forum open on {TCP_HOST}:{TCP_PORT}")

        try:
            while True:
                try:
                    sock, address= server.accept()
                except socket.timeout:
                    continue
                print(f"Connection from {address}")
                threading.Thread(
                    target=handle_client, args=(sock,), daemon=True
                ).start()
        except KeyboardInterrupt:
            print("\nForum Closed")


if __name__=="__main__":
    main()