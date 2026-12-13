import threading

clients= []
lock= threading.RLock()
presence_lock= threading.Lock()


class Client:
    def __init__(self, sock):
        self.sock= sock
        self.name= None
        self.role= "citizen"
        self.room= None
        self.ejected= False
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
        if client not in clients:
            return False
        clients.remove(client)
        return True


def broadcast(data, room):
    with lock:
        members= [c for c in clients if c.room==room]
    for client in members:
        client.send(data)

def everyone():
    with lock:
        return list(clients)

def find(name):
    with lock:
        return next((c for c in clients if c.name.lower()==name.lower()), None)