import json
import socket
import sqlite3
from datetime import datetime, timezone

from config import (
    ARCHIVE_LIMIT,
    DEFAULT_ROOMS,
    MAX_LINE_BYTES,
    MAX_MESSAGE_LENGTH,
    MAX_ROOMS,
)
from database import db
from server import state

CLIENT_TYPES= (
    "register", "login", "join", "chat", "private",
    "kick", "ban", "pardon", "create", "archive",
)
FIELDS= ("username", "password", "room", "recipient", "text")
FIELD_LIMIT = MAX_LINE_BYTES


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
        chunk= sock.recv(4096)
        if not chunk:
            return
        buffer+=chunk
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
    except UnicodeDecodeError:
        raise ValueError("Message is not valid UTF-8")

    if not isinstance(data, dict) or data.get("type") not in CLIENT_TYPES:
        raise ValueError("Unknown message type")

    message= {"type": data["type"]}
    for field in FIELDS:
        value= data.get(field, "")
        if not isinstance(value, str):
            raise ValueError(f"{field} must be text")
        value.encode("utf-8")
        if len(value)>FIELD_LIMIT:
            raise ValueError(f"{field} is too long")
        message[field]= value

    message["text"]= message["text"].strip()
    if len(message["text"])>MAX_MESSAGE_LENGTH:
        raise ValueError("Message is too long")
    if message["type"] in ("chat", "private") and not message["text"]:
        raise ValueError("Message is empty")
    return message


def send_error(client, text):
    client.send(encode(make_message("error", text=text)))

def notice(room, text):
    state.broadcast(encode(make_message("notice", text=text, room=room)), room)

def send_citizens():
    with state.presence_lock:
        online= state.everyone()
        message= make_message("users")
        message["users"]= [
            {"name": c.name, "role": c.role, "room": c.room} for c in online
        ]
        message["rooms"]= db.list_rooms()
        data= encode(message)
        for c in online:
            c.send(data)


def send_history(client):
    for row in db.room_history(client.room):
        message= make_message("history", row["sender"], row["text"], room=client.room)
        message["time"]= row["created_at"]
        client.send(encode(message))


def register(client, username, password):
    name= username.strip()
    if client.name:
        send_error(client, "You are already logged in")
    elif not (name.isascii() and name.isalnum() and len(name)<=20):
        send_error(client, "Name: 1-20 English letters or numbers")
    elif not 6<=len(password)<=64:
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

    if db.is_banned(user["username"]):
        send_error(client, "You have been exiled")
        return

    client.role= user["role"]
    client.room= DEFAULT_ROOMS[0]
    if not state.add(client, user["username"]):
        client.role= "citizen"
        client.room= None
        send_error(client, "That citizen is already online")
        return

    title= "Censor" if client.role == "censor" else "Citizen"
    welcome= f"Welcome, {title} {client.name}. You are in {client.room}"
    client.send(encode(make_message("ok", text=welcome, room=client.room)))
    send_history(client)
    notice(client.room, f"{client.name} joined {client.room}")
    send_citizens()


def join(client, name):
    rooms= db.list_rooms()
    room= next((r for r in rooms if r.lower() == name.strip().lower()), None)
    if room is None:
        send_error(client, "Forums: " + ", ".join(rooms))
    elif room== client.room:
        send_error(client, f"You are already in {room}")
    else:
        old_room, client.room= client.room, room
        notice(old_room, f"{client.name} left {old_room}")
        client.send(encode(make_message("ok", text=f"You are in {room}", room=room)))
        send_history(client)
        notice(room, f"{client.name} joined {room}")
        send_citizens()

def create_room(client, name):
    name= " ".join(name.split())
    rooms= db.list_rooms()
    if client.role!="censor":
        send_error(client, "Only a Censor can do that")
    elif not (3<=len(name) <= 30 and name.isascii() and name.replace(" ", "").isalnum()):
        send_error(client, "Forum name: 3-30 English letters, numbers or spaces")
    elif name.lower() in [r.lower() for r in rooms]:
        send_error(client, "That forum already exists")
    elif len(rooms)>=MAX_ROOMS:
        send_error(client, "There are too many forums")
    else:
        db.add_room(name)
        client.send(encode(make_message("ok", text=f"{name} is now open")))
        send_citizens()

def send_archive(client):
    for row in db.room_history(client.room, ARCHIVE_LIMIT):
        message= make_message("archive", row["sender"], row["text"], room=client.room)
        message["time"]= row["created_at"]
        client.send(encode(message))


def private(client, recipient, text):
    target= state.find(recipient.strip())
    if target is None:
        send_error(client, "That citizen is not online")
    elif target is client:
        send_error(client, "You cannot send a scroll to yourself")
    else:
        data= encode(make_message("private", client.name, text, recipient=target.name))
        target.send(data)
        client.send(data)


def leave(client, text):
    if state.remove(client):
        notice(client.room, text)
        send_citizens()


def eject(target, what):
    target.ejected= True
    target.send(encode(make_message("notice", text=f"You have been {what}")))
    leave(target, f"{target.name} was {what}")
    try:
        target.sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def moderate(client, action, name):
    if client.role!="censor":
        send_error(client, "Only a Censor can do that")
        return

    user= db.find_user(name.strip())
    if user is None:
        send_error(client, "No such citizen")
        return
    if action=="pardon":
        if db.pardon(user["username"]):
            text= f"{user['username']} was pardoned"
            client.send(encode(make_message("ok", text=text)))
        else:
            send_error(client, "That citizen is not exiled")
        return
    if user["role"]=="censor":
        send_error(client, "A Censor cannot be ejected or exiled")
        return

    target= state.find(user["username"])

    if action=="kick" and target is None:
        send_error(client, "That citizen is not online")
        return

    if action=="ban":
        created= db.ban_user(user["username"], client.name)
        if not created:
            send_error(client, "That citizen is already exiled")
            return
        what= "exiled"
    else:
        what= "ejected from the Forum"

    if target:
        eject(target, what)
    client.send(encode(make_message("ok", text=f"{user['username']} was {what}")))


def route(client, message):
    if message["type"]=="register":
        register(client, message["username"], message["password"])
    elif message["type"]=="login":
        login(client, message["username"], message["password"])
    elif not client.name:
        send_error(client, "Log in first")
    elif message["type"]=="join":
        join(client, message["room"])
    elif message["type"]=="create":
        create_room(client, message["room"])
    elif message["type"]=="archive":
        send_archive(client)
    elif message["type"]=="private":
        private(client, message["recipient"], message["text"])
    elif message["type"] in ("kick", "ban", "pardon"):
        moderate(client, message["type"], message["recipient"])
    elif message["type"]=="chat":
        reply= make_message("chat", client.name, message["text"], room=client.room)
        db.save_message(client.room, client.name, message["text"], reply["time"])
        state.broadcast(encode(reply), client.room)
    else:
        send_error(client, "Not available yet")

def handle_client(sock):
    client= state.Client(sock)
    try:
        for line in read_lines(sock):
            if client.ejected:
                break
            try:
                message= parse_message(line)
            except ValueError as error:
                send_error(client, str(error))
                continue
            try:
                route(client, message)
            except (ValueError, sqlite3.Error) as error:
                send_error(client, f"Server error: {error}")
    except (OSError, ValueError):
        pass
    finally:
        if client.name:
            leave(client, f"{client.name} left {client.room}")
        sock.close()