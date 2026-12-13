from pathlib import Path

BASE_DIR= Path(__file__).parent
DB_PATH= BASE_DIR / "database" / "forum.db"

TCP_HOST= "127.0.0.1"
TCP_PORT= 55555

WS_HOST= "127.0.0.1"
WS_PORT= 8765
WEB_PORT= 8080

DEBUG= True

DEFAULT_ROOMS= ["Forum Romanum", "Via Appia", "Senate Floor", "Legion Camp"]
MAX_ROOMS= 12
ARCHIVE_LIMIT= 500

MAX_MESSAGE_LENGTH= 500
MAX_LINE_BYTES= 8192
HISTORY_LIMIT= 50