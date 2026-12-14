# Tabellarius: Imperial Relay Network

A real-time TCP chatroom with a browser interface and an Ancient Roman Forum theme.

## Features

- Registration and login with hashed passwords
- Multiple forums, with join and leave notices
- Online citizens list
- Private messages (Wax-Sealed Scrolls)
- Message timestamps and history (Tabularium)
- Edit and delete forum messages
- User-created forums, each moderated by its creator
- Eject, exile and pardon

## How it works

```
Browser  <--WebSocket-->  Bridge  <--TCP-->  Server  <-->  SQLite
```

The server handles the chat rules over raw TCP, with one thread per client. Messages are JSON, one per line. The bridge passes messages between the browser and the server.

**Built with:** Python (`socket`, `threading`, `sqlite3`), `websockets`, HTML, CSS and JavaScript.

## Getting started

You need Python 3.10 or newer.

```bash
git clone https://github.com/mone-esha/Tabellarius-chatroom.git
cd Tabellarius-chatroom
pip install "websockets>=13"
```

Run each command in its own terminal, from the project folder:

```bash
python -m server.server
python -m bridge.ws_bridge
python -m http.server 8080 --bind 127.0.0.1 -d web
```

Open http://127.0.0.1:8080 and register. Use a second window to chat as another user.

## Roles

| Role | Can do |
|---|---|
| Citizen | Chat, send private scrolls, create forums, edit and delete own messages |
| Forum owner 👑 | Also eject, exile, pardon and delete messages in their own forum |
| Censor ⚖️ | The same moderation powers in every forum |

To appoint a Censor, register the account, run this, then log in again:

```bash
python -m database.db censor <name>
```

## Using the app

| Action | How |
|---|---|
| Change forum | Click a forum and confirm |
| Create a forum | **+ New Forum** |
| Send a private message | Click a citizen's name, then **Scroll** |
| Edit or delete a message | ✎ or 🗑 on the message |
| Read past messages | **View History** |
| Eject or exile | Click a citizen's name |
| Pardon | **Pardon an Exile** or `/pardon <name>` |

An exile applies to one forum. A pardon must be issued from that forum.

## Project structure

```
├── config.py          # ports, forums and limits
├── server/
│   ├── server.py      # accepts TCP connections
│   ├── handler.py     # message format and chat rules
│   └── state.py       # who is online
├── database/
│   └── db.py          # accounts, forums, messages, bans
├── bridge/
│   └── ws_bridge.py   # WebSocket to TCP
└── web/
    ├── index.html
    ├── app.js
    ├── styles.css
    └── meander.svg    # border pattern
```

## Limitations

- Private messages are not saved.
- A maximum of 12 forums.

## Future Implementation
- File sharing.