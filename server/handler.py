import json
from datetime import datetime, timezone

from config import MAX_LINE_BYTES, MAX_MESSAGE_LENGTH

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
        if ot chuck:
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
    if message["type"] in ("chat", private) and not message["text"]:
        raise ValueError("Message is empty")
    return message

