import json
from datetime import datetime, timezone

from config import DEFAULT_ROOMS, MAX_LINE_BYTES, MAX_MESSAGE_LENGTH
from database import db
from server import state

CLIENT_TYPES= ("register", "login", "join", "chat", 
"private", "kick", "ban")
FIELDS= ("username", "password", "room", "recipient", "text")

def make_message(type, sender="", text="", room=None, recipient=None):
    return {
        "type": type,
        "room": room,
        "sender": sender,
        "recipient": recipient,
        "text": text,
        "time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

def encode(message):
    return (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")

def read_lines(sock):
    buffer= b""
    while True:
        chuck= sock.recv(4096)
        if not chuck:
            return
        buffer+=chuck
        while b"\n" in buffer:
            line, buffer= buffer.split(b"\n", 1)
            if len(line)>MAX_LINE_BYTES:
                raise ValueError("Line is too long")
            yield line
        if len(buffer)>MAX_LINE_BYTES:
            raise ValueError("Line is too long")

def parse_message(line):
    try:
        data= json.loads(line.decode("utf-8"))
    except RecursionError:
        raise ValueError("Message is nested too deeply")

    if not isinstance(data, dict) or data.get("type") not in CLIENT_TYPES:
        raise ValueError("Unknown message type")

    message= {"type": data["type"]}
    for field in FIELDS:
        value= data.get(field, "")

        if not isinstance(value, str):
            raise ValueError(f"{field} must be text")
        value.encode("utf-8")
        message[field]= value

    message["text"]= message["text"].strip()
    if len(message["text"])>MAX_MESSAGE_LENGTH:
        raise ValueError("Messgae is too long")
    if message["type"] in ("chat", "private") and not message["text"]:
        raise ValueError("Message is empty")
    return message

def send_error(client, text):
    client.send(encode(make_message("error", text=text)))

def notice(text):
    state.broadcast(encode(make_message("notice", text=text)))

def register(client, username, password):
    name= username.strip()
    if client.name:
        send_error(client, "You are already logged in")
    elif not (name.isascii() and name.isalnum() and len(name)<=20):
        send_error(client, "Name: 1-20 English letters or numbers")
    elif not 6<=len(password) <= 64:
        send_error(client, "Password: 6-64 characters")
    elif not db.create_user(name, password):
        send_error(client, "That name is already registered")
    else:
        login(client, name, password)


def login(client, username, password):
    if client.name:
        send_error(client, "You are already logged in")
        return

    user= db.check_login(username.strip(), password)
    if user is None:
        send_error(client, "Wrong name or password")
        return

    client.role= user["role"]
    if not state.add(client, user["username"]):
        send_error(client, "That citizen is already online")
        return

    title= "Censor" if client.role=="censor" else "Citizen"
    client.send(encode(make_message("ok", text=f"Welcome, {title} {client.name}")))
    notice(f"{client.name} entered the Forum")


def route(client, message):
    if message["type"]=="register":
        register(client, message["username"], message["password"])
    elif message["type"]=="login":
        login(client, message["username"], message["password"])
    elif not client.name:
        send_error(client, "Log in first")
    elif message["type"]=="chat":
        reply= make_message("chat", client.name, message["text"], room=DEFAULT_ROOMS[0])
        state.broadcast(encode(reply))
    else:
        send_error(client, "Not available yet")

def handle_client(sock):
    client= state.Client(sock)
    try:
        for line in read_lines(sock):
            try:
                message= parse_message(line)
            except ValueError as error:
                send_error(client, str(error))
                continue
            route(client, message)
    except (OSError, ValueError):
        pass
    finally:
        state.remove(client)
        if client.name:
            notice(f"{client.name} left the Forum")
        sock.close()

