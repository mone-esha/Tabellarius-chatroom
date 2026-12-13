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
let farewell = ""; // why we were disconnected
let myName = "";
let iAmCensor = false;
let currentRoom = "";
let rooms = [];
let view = { type: "room" }; // "room", "scroll" (with key) or "archive"
let roomLines = [];
let archiveLines = [];
const scrolls = new Map(); // lowercase name -> { name, lines, unread }

function send(message) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify(message));
  }
}

// textContent (never innerHTML) keeps other people's text harmless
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
  currentRoom = "";
  myName = "";
  view = { type: "room" };
  roomLines = [];
  archiveLines = [];
  scrolls.clear();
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
  } else if (m.type === "private") {
    addScroll(m);
  } else if (m.type === "archive") {
    appendArchive(messageLine(m, true));
  } else if (m.type === "users") {
    rooms = m.rooms;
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

// ---------- the message feed ----------

function messageLine(m, withDate) {
  const options = { hour: "2-digit", minute: "2-digit", hour12: false };
  if (withDate) Object.assign(options, { day: "numeric", month: "short" });
  const time = new Date(m.time).toLocaleString([], options);
  const mine = Boolean(myName) && m.sender.toLowerCase() === myName.toLowerCase();

  const line = element("div", "", `msg-row ${mine ? "msg-self" : "msg-other"}`);
  const timeEl = element("span", `[${time}]`, "msg-time");
  const senderEl = element("strong", `${m.sender}: `, "msg-sender");
  const textEl = element("span", m.text, "msg-text");

  // Own messages: sender -> text -> time, so the timestamp sits on the
  // right edge of the bubble. Others: time -> sender -> text.
  if (mine) line.append(senderEl, textEl, timeEl);
  else line.append(timeEl, senderEl, textEl);
  return line;
}

const systemLine = (text) => element("div", `📯 ${text}`, "msg-row msg-system");

function addToRoom(line) {
  roomLines.push(line);
  if (view.type === "room") {
    // Incremental append — avoids rebuilding the whole feed per message.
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

// errors and hints appear in whatever is on screen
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
      const active = view.type === "room" && room === currentRoom ? " active" : "";
      const item = element("li", room, "forum-item" + active);
      item.addEventListener("click", async () => {
        if (room === currentRoom) {
          view = { type: "room" };
          refresh();
        } else if (await ask("Enter Forum", `Leave ${currentRoom} and enter ${room}?`, "Enter")) {
          send({ type: "join", room });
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
  scroll.lines.push(messageLine(m));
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

  if (iAmCensor && user.role !== "censor") {
    actions.append(
      button("🚪 Eject", () => send({ type: "kick", recipient: user.name }), "act"),
      button(
        "⛓️ Exile",
        async () => {
          const text = `Exile ${user.name}? They cannot return until pardoned.`;
          if (await ask("Exile", text, "Exile")) send({ type: "ban", recipient: user.name });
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
  $("citizen-badge").textContent = `Citizen: ${myName}${iAmCensor ? " [Censor]" : ""}`;
  $("new-forum-btn").hidden = !iAmCensor;
  $("pardon-btn").hidden = !iAmCensor;
  $("online-count").textContent = `Online: ${users.length}`;

  $("citizen-list").replaceChildren(
    ...users.map((user) => {
      const row = element("li", "", "citizen-row");
      const censor = user.role === "censor" ? " ⚖️" : "";
      const you = me && user.name === me.name ? " (You)" : "";
      const name = element("span", user.name + censor + you, "citizen-name");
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