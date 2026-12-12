import threading

clients= []
lock= threading.Lock()

class Client:
    def __init__(self, sock):
        self.sock= sock
        self.name= None
        self.role = "citizen"
        self.send_lock= threading.Lock()
    
    def send(self, data):
        try:
            with self.send_lock:
                self.sock.sendall(data)
        except OSError:
            pass

def add(client, name):
    with lock:
        if any(c.name.lower()==name.lower() for c in clients):
            return False
        client.name= name
        clients.append(client)
        return True

def remove(client):
    with lock:
        if client in clients:
            clients.remove(client)

def broadcast(data):
    with lock:
        everyone= list(clients)
    for client in everyone:
        client.send(data)