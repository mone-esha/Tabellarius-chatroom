const WS_URL = "ws://127.0.0.1:8765";
const DESCRIPTIONS = {
  "Forum Romanum": "Open dispatch for all registered citizens",
  "Via Appia": "News from the road",
  "Senate Floor": "Matters of the Republic",
  "Legion Camp": "Talk among the soldiers",
};

const $ = (id) => document.getElementById(id);
$("message-input").maxLength = 500;

let socket = null;
let farewell = "";
let myName = "";
let iAmCensor = false;
let iAmOwner = false;
let currentRoom = "";
let rooms = [];              // [{name, owner}]
let view = { type: "room" };
let roomLines = [];          // array of DOM nodes, one per visible message/system line
let archiveLines = [];
const scrolls = new Map();   // lowercase name -> { name, lines, unread }
// id -> { el, msg } for every rendered chat message (room, archive, or scroll)
const messageIndex = new Map();

function send(message) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify(message));
  }
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(label, onClick, className) {
  const node = element("button", label, className);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

function roomOwnerName(room) {
  const r = rooms.find((x) => x.name === room);
  return r ? r.owner : null;
}

function isOwnerOfCurrentRoom() {
  const owner = roomOwnerName(currentRoom);
  return Boolean(owner) && owner.toLowerCase() === myName.toLowerCase();
}

// ---------- signing in ----------

$("auth-form").addEventListener("submit", (event) => {
  event.preventDefault();
  myName = $("username-input").value.trim();
  farewell = "";
  $("auth-error").textContent = "";

  const request = {
    type: event.submitter && event.submitter.value === "register" ? "register" : "login",
    username: myName,
    password: $("admin-pass-input").value,
  };

  if (socket && socket.readyState === WebSocket.OPEN) return send(request);
  if (socket && socket.readyState === WebSocket.CONNECTING) return;

  socket = new WebSocket(WS_URL);
  socket.onopen = () => send(request);
  socket.onmessage = (e) => receive(JSON.parse(e.data));
  socket.onclose = disconnected;
});

function disconnected() {
  iAmCensor = false;
  iAmOwner = false;
  currentRoom = "";
  myName = "";
  view = { type: "room" };
  roomLines = [];
  archiveLines = [];
  scrolls.clear();
  messageIndex.clear();
  $("message-feed").replaceChildren();
  $("citizen-list").replaceChildren();
  $("scroll-list").replaceChildren();
  $("online-count").textContent = "Online: 0";
  $("citizen-badge").textContent = "Citizen: Guest";
  $("auth-error").textContent = farewell || "Disconnected. Is the server running?";
  $("auth-modal").classList.add("open");
  socket = null;
}

// ---------- incoming messages ----------

function receive(m) {
  if (m.type === "ok") {
    if (m.room) {
      enterRoom(m.room);
      addToRoom(systemLine(m.text));
    } else {
      showSystem(m.text);
    }
  } else if (m.type === "error") {
    if ($("auth-modal").classList.contains("open")) $("auth-error").textContent = m.text;
    else showSystem(m.text);
  } else if (m.type === "notice") {
    if (m.text.startsWith("You have been")) farewell = m.text;
    addToRoom(systemLine(m.text));
  } else if (m.type === "chat" || m.type === "history") {
    addToRoom(messageLine(m, m.type === "history"));
  } else if (m.type === "chat_edit") {
    applyEdit(m);
  } else if (m.type === "chat_delete") {
    applyDelete(m);
  } else if (m.type === "private") {
    addScroll(m);
  } else if (m.type === "archive") {
    appendArchive(messageLine(m, true));
  } else if (m.type === "users") {
    rooms = m.rooms || [];
    // If our current room vanished (shouldn't happen), fall back gracefully.
    if (!rooms.some((r) => r.name === currentRoom) && rooms.length) {
      currentRoom = rooms[0].name;
    }
    showCitizens(m.users);
    showForums();
  }
}

function enterRoom(room) {
  currentRoom = room;
  view = { type: "room" };
  roomLines = [];
  shownLines = null;
  $("auth-modal").classList.remove("open");
  $("admin-pass-input").value = "";
  refresh();
  $("message-input").focus();
}

function messageLine(m, withDate, opts = {}) {
  const options = { hour: "2-digit", minute: "2-digit", hour12: false };
  if (withDate) Object.assign(options, { day: "numeric", month: "short" });
  const time = new Date(m.time).toLocaleString([], options);
  const mine = Boolean(myName) && m.sender.toLowerCase() === myName.toLowerCase();

  const line = element("div", "", `msg-row ${mine ? "msg-self" : "msg-other"}`);
  line.dataset.id = String(m.id ?? "");

  if (m.deleted) {
    line.classList.add("msg-deleted");
    line.append(element("em", "[message deleted]", "msg-text"));
    return line;
  }

  const header = element("div", "", "msg-header");
  header.append(
    element("span", mine ? `${m.sender} (You)` : m.sender, "msg-sender"),
    element("span", time, "msg-time"),
  );

  const body = element("span", m.text, "msg-text");
  if (m.edited) body.append(element("span", " (edited)", "msg-edited"));

  line.append(header, body);

  // No edit/delete controls on private scrolls (server rejects them anyway).
  if (!opts.private) {
    const canEdit = mine;
    const canDeleteAnyInRoom = iAmCensor || iAmOwner;
    if (canEdit || canDeleteAnyInRoom) {
      const actions = element("div", "", "msg-actions");
      if (canEdit) {
        actions.append(
          button("✎", (ev) => {
            ev.stopPropagation();
            promptEdit(m);
          }, "msg-act"),
        );
      }
      if (canEdit || canDeleteAnyInRoom) {
        actions.append(
          button("🗑", (ev) => {
            ev.stopPropagation();
            send({ type: "delete", id: m.id });
          }, "msg-act danger"),
        );
      }
      line.append(actions);
    }
  }

  messageIndex.set(m.id, { el: line, msg: { ...m, mine } });
  return line;
}

const systemLine = (text) => element("div", `📯 ${text}`, "msg-row msg-system");

function addToRoom(line) {
  roomLines.push(line);
  if (view.type === "room") {
    const feed = $("message-feed");
    const atBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 40;
    feed.appendChild(line);
    if (atBottom) feed.scrollTop = feed.scrollHeight;
    shownLines = roomLines;
  }
}

function appendArchive(line) {
  archiveLines.push(line);
  if (view.type === "archive") {
    const feed = $("message-feed");
    const atBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 40;
    feed.appendChild(line);
    if (atBottom) feed.scrollTop = feed.scrollHeight;
    shownLines = archiveLines;
  }
}

function promptEdit(m) {
  const text = window.prompt("Edit your dispatch:", m.text);
  if (text === null) return;
  const trimmed = text.trim();
  if (!trimmed || trimmed === m.text) return;
  send({ type: "edit", id: m.id, text: trimmed });
}

function applyEdit(m) {
  const entry = messageIndex.get(m.id);
  if (!entry) return;
  // Rebuild the line in place: rebuild via messageLine with updated data.
  const replacement = messageLine(
    {
      id: m.id,
      sender: m.sender,
      text: m.text,
      time: m.time,
      edited: true,
    },
    false,
  );
  entry.el.replaceWith(replacement);
}

function applyDelete(m) {
  const entry = messageIndex.get(m.id);
  if (!entry) return;
  entry.el.classList.add("msg-deleted");
  entry.el.replaceChildren(element("em", "[message deleted]", "msg-text"));
  entry.msg.deleted = true;
}

function showSystem(text) {
  const line = systemLine(text);
  if (view.type === "scroll") {
    const scroll = scrolls.get(view.key);
    if (scroll) scroll.lines.push(line);
    else return;
  } else if (view.type === "archive") {
    archiveLines.push(line);
  } else {
    roomLines.push(line);
  }
  showView();
}

let shownLines = null;

function showView() {
  let title = currentRoom.toUpperCase();
  let description = DESCRIPTIONS[currentRoom] || "A new forum of the Republic";
  let lines = roomLines;

  const ownerName = roomOwnerName(currentRoom);
  if (ownerName) description = `${description} · Censor: ${ownerName} 👑`;

  if (view.type === "scroll") {
    const scroll = scrolls.get(view.key);
    if (!scroll) {
      view = { type: "room" };
      return showView();
    }
    title = `✉️ SCROLL WITH ${scroll.name.toUpperCase()}`;
    description = "Only the two of you see this";
    lines = scroll.lines;
  } else if (view.type === "archive") {
    title = `TABULARIUM: ${currentRoom.toUpperCase()}`;
    description = "Past records. Choose a forum to return.";
    lines = archiveLines;
  }

  $("active-forum-title").textContent = title;
  $("active-forum-desc").textContent = description;
  const feed = $("message-feed");
  const top = feed.scrollTop;
  const readingOlder =
    lines === shownLines && feed.scrollHeight - top - feed.clientHeight > 40;
  feed.replaceChildren(...lines);
  feed.scrollTop = readingOlder ? top : feed.scrollHeight;
  shownLines = lines;
}

function refresh() {
  showForums();
  showScrolls();
  showView();
}

function ask(title, text, okLabel, needsName) {
  const dialog = $("ask-dialog");
  const input = $("ask-input");
  $("ask-title").textContent = title;
  $("ask-text").textContent = text;
  $("ask-yes").textContent = okLabel;
  input.value = "";
  input.hidden = !needsName;
  input.required = needsName;
  dialog.returnValue = "";
  dialog.showModal();

  return new Promise((resolve) => {
    dialog.addEventListener(
      "close",
      () => {
        if (dialog.returnValue !== "yes") resolve(null);
        else resolve(needsName ? input.value.trim() : true);
      },
      { once: true },
    );
  });
}

// ---------- forums ----------

function showForums() {
  $("forum-list").replaceChildren(
    ...rooms.map((room) => {
      const active = view.type === "room" && room.name === currentRoom ? " active" : "";
      const owned = room.owner && room.owner.toLowerCase() === myName.toLowerCase();
      const star = owned ? " 👑" : "";
      const label = `${room.name}${star}`;
      const item = element("li", label, "forum-item" + active);
      if (owned) item.classList.add("owned");
      item.addEventListener("click", async () => {
        if (room.name === currentRoom) {
          view = { type: "room" };
          refresh();
        } else if (
          await ask(
            "Enter Forum",
            `Leave ${currentRoom} and enter ${room.name}?`,
            "Enter",
          )
        ) {
          send({ type: "join", room: room.name });
        }
      });
      return item;
    }),
  );
}

$("new-forum-btn").addEventListener("click", async () => {
  const room = await ask("New Forum", "Name the new forum.", "Create", true);
  if (room) send({ type: "create", room });
});

$("pardon-btn").addEventListener("click", async () => {
  const name = await ask("Pardon an Exile", "Name of the exiled citizen.", "Pardon", true);
  if (name) send({ type: "pardon", recipient: name });
});

$("view-history-btn").addEventListener("click", () => {
  view = { type: "archive" };
  archiveLines = [];
  shownLines = null;
  refresh();
  send({ type: "archive" });
});

// ---------- citizens and private scrolls ----------

function openScroll(name) {
  const key = name.toLowerCase();
  if (!scrolls.has(key)) scrolls.set(key, { name, lines: [], unread: 0 });
  scrolls.get(key).unread = 0;
  view = { type: "scroll", key };
  refresh();
  $("message-input").focus();
}

function addScroll(m) {
  const mine = m.sender.toLowerCase() === myName.toLowerCase();
  const name = mine ? m.recipient : m.sender;
  const key = name.toLowerCase();
  if (!scrolls.has(key)) scrolls.set(key, { name, lines: [], unread: 0 });

  const scroll = scrolls.get(key);
  scroll.lines.push(messageLine(m, false, { private: true }));
  if (view.type === "scroll" && view.key === key) showView();
  else if (!mine) scroll.unread += 1;
  showScrolls();
}

function showScrolls() {
  $("scroll-list").replaceChildren(
    ...[...scrolls].map(([key, scroll]) => {
      const unread = scroll.unread ? ` (${scroll.unread} new)` : "";
      const active = view.type === "scroll" && view.key === key ? " active" : "";
      const item = element("li", `✉️ ${scroll.name}${unread}`, "forum-item" + active);
      item.addEventListener("click", () => openScroll(scroll.name));
      return item;
    }),
  );
}

let selected = "";
let citizens = [];

function citizenActions(user) {
  const actions = element("div", "", "mod-actions");
  actions.append(button("✉️ Scroll", () => openScroll(user.name), "act"));
  const canModerate =
    (iAmCensor || iAmOwner) &&
    user.role !== "censor" &&
    !(user.owner && user.room === currentRoom);

  if (canModerate) {
    actions.append(
      button("🚪 Eject", () => send({ type: "kick", recipient: user.name }), "act"),
      button(
        "⛓️ Exile",
        async () => {
          const text = `Exile ${user.name} from ${currentRoom}? They cannot return until pardoned.`;
          if (await ask("Exile", text, "Exile"))
            send({ type: "ban", recipient: user.name });
        },
        "act danger",
      ),
    );
  }
  return actions;
}

function showCitizens(users) {
  citizens = users;
  const me = users.find((u) => u.name.toLowerCase() === myName.toLowerCase());
  if (me) {
    myName = me.name;
    iAmCensor = me.role === "censor";
  }
  iAmOwner = isOwnerOfCurrentRoom();

  // Badge: build [Owner] and/or [Censor].
  const marks = [];
  if (iAmOwner) marks.push("[Owner]");
  if (iAmCensor) marks.push("[Censor]");
  $("citizen-badge").textContent = `Citizen: ${myName}${marks.length ? " " + marks.join(" ") : ""}`;
  $("new-forum-btn").hidden = false; // anyone can create a forum now
  $("pardon-btn").hidden = !(iAmCensor || iAmOwner);
  $("online-count").textContent = `Online: ${users.length}`;

  $("citizen-list").replaceChildren(
    ...users.map((user) => {
      const row = element("li", "", "citizen-row");
      const ownerMark = user.owner ? " 👑" : "";
      const censorMark = user.role === "censor" ? " ⚖️" : "";
      const you = me && user.name === me.name ? " (You)" : "";
      const name = element("span", user.name + ownerMark + censorMark + you, "citizen-name");
      name.title = `In ${user.room}`;
      row.append(name);

      if (!me || user.name !== me.name) {
        name.addEventListener("click", () => {
          selected = selected === user.name ? "" : user.name;
          showCitizens(citizens);
        });
        if (selected === user.name) row.append(citizenActions(user));
      }
      return row;
    }),
  );
}

// ---------- writing ----------

$("dispatch-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const text = $("message-input").value.trim();
  if (!text) return;

  if (text.startsWith("/")) {
    const parts = text.split(/\s+/);
    const command = parts[0];
    const name = parts[1];
    if (command === "/pardon" && name && parts.length === 2) {
      send({ type: "pardon", recipient: name });
      $("message-input").value = "";
    } else {
      showSystem("The only command here is /pardon <name>");
    }
    return;
  }

  if (view.type === "scroll") {
    const scroll = scrolls.get(view.key);
    if (!scroll) return;
    send({ type: "private", recipient: scroll.name, text });
    $("message-input").value = "";
  } else if (view.type === "archive") {
    showSystem("Choose a forum before you write");
  } else {
    send({ type: "chat", text });
    $("message-input").value = "";
  }
});