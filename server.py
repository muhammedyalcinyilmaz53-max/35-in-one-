import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "35-in-1-data.sqlite3"
SESSIONS = {}
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30


def db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database():
    with db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'member',
                approved INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );
            """
        )
        row = connection.execute(
            "SELECT id FROM users WHERE role = 'admin' LIMIT 1"
        ).fetchone()
        if not row:
            username = "admin"
            password = "".join(
                secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789")
                for _ in range(20)
            )
            connection.execute(
                "INSERT INTO users(username, display_name, password_hash, role, approved) "
                "VALUES (?, ?, ?, 'admin', 1)",
                (username, "Yonetici", hash_password(password)),
            )
            print(f"Ilk yonetici sifresi: {password}")
            print("Bu sifreyi guvenli bir yere kaydedin.")


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 240000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password, stored):
    try:
        algorithm, salt, expected = stored.split("$", 2)
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 240000).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, AttributeError):
        return False


def get_user_from_handler(handler):
    auth = handler.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth[7:]
    session = SESSIONS.get(token)
    if not session:
        return None
    import time
    if session["expires"] < time.time():
        SESSIONS.pop(token, None)
        return None
    with db() as connection:
        return connection.execute(
            "SELECT id, username, display_name, role, approved FROM users WHERE id = ?",
            (session["user_id"],),
        ).fetchone()


class AppHandler(BaseHTTPRequestHandler):
    server_version = "35-in-1-server/1.0"

    def log_message(self, format, *args):
        print("%s - %s" % (self.address_string(), format % args))

    def send_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path):
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content = path.read_bytes()
        content_type = "application/octet-stream"
        suffix = path.suffix.lower()
        if suffix == ".html":
            content_type = "text/html; charset=utf-8"
        elif suffix == ".js":
            content_type = "text/javascript; charset=utf-8"
        elif suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif suffix == ".json":
            content_type = "application/json; charset=utf-8"
        elif suffix == ".webmanifest":
            content_type = "application/manifest+json; charset=utf-8"
        elif suffix == ".svg":
            content_type = "image/svg+xml"
        elif suffix == ".png":
            content_type = "image/png"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 65536:
            raise ValueError("Gecersiz istek")
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path in (
            "/",
            "/index.html",
            "/ana-sayfa",
            "/ana-sayfa.html",
            "/35",
            "/35-in-1",
        ):
            path = "/35 in 1.html"


        if path == "/api/me":
            user = get_user_from_handler(self)
            if not user:
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Oturum acilmalidir"})
                return
            self.send_json(HTTPStatus.OK, dict(user))
            return

        if path == "/api/messages":
            user = get_user_from_handler(self)
            if not user or not user["approved"]:
                self.send_json(HTTPStatus.FORBIDDEN, {"error": "Kullanici onaylanmadi"})
                return
            with db() as connection:
                rows = connection.execute(
                    "SELECT m.id, m.content, m.created_at, u.display_name, u.username, u.role "
                    "FROM messages m JOIN users u ON u.id = m.user_id "
                    "ORDER BY m.id DESC LIMIT 100"
                ).fetchall()
            self.send_json(HTTPStatus.OK, {"messages": [dict(row) for row in reversed(rows)]})
            return

        if path == "/api/users":
            user = get_user_from_handler(self)
            if not user or user["role"] != "admin":
                self.send_json(HTTPStatus.FORBIDDEN, {"error": "Yonetici yetkisi gerekir"})
                return
            with db() as connection:
                rows = connection.execute(
                    "SELECT id, username, display_name, role, approved, created_at "
                    "FROM users ORDER BY id"
                ).fetchall()
            self.send_json(HTTPStatus.OK, {"users": [dict(row) for row in rows]})
            return

        target = ROOT / path.lstrip("/")
        if target.resolve().is_relative_to(ROOT.resolve()):
            self.send_file(target)
        else:
            self.send_error(HTTPStatus.FORBIDDEN)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/api/register":
            try:
                body = self.read_json()
                username = str(body.get("username", "")).strip().lower()
                display_name = str(body.get("display_name", "")).strip()
                password = str(body.get("password", "")).strip()
                if not username or not display_name or len(username) > 40:
                    self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Kullanici bilgileri eksik"})
                    return
                if len(password) < 8:
                    self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Sifre en az 8 karakter olmali"})
                    return
                with db() as connection:
                    try:
                        connection.execute(
                            "INSERT INTO users(username, display_name, password_hash, role, approved) "
                            "VALUES (?, ?, ?, 'member', 0)",
                            (username, display_name, hash_password(password)),
                        )
                    except sqlite3.IntegrityError:
                        self.send_json(HTTPStatus.CONFLICT, {"error": "Bu kullanici adi kullaniliyor"})
                        return
                self.send_json(HTTPStatus.CREATED, {"message": "Kayit yapildi. Yonetici onayi bekleniyor."})
            except (json.JSONDecodeError, ValueError):
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Gecersiz istek"})
            return

        if parsed.path == "/api/login":
            try:
                body = self.read_json()
                username = str(body.get("username", "")).strip().lower()
                password = str(body.get("password", "")).strip()
                with db() as connection:
                    user = connection.execute(
                        "SELECT id, username, display_name, password_hash, role, approved "
                        "FROM users WHERE username = ?",
                        (username,),
                    ).fetchone()
                if not user or not verify_password(password, user["password_hash"]):
                    self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Kullanici adi veya sifre yanlis"})
                    return
                if not user["approved"]:
                    self.send_json(HTTPStatus.FORBIDDEN, {"error": "Hesabiniz yonetici onayi bekliyor"})
                    return
                token = secrets.token_urlsafe(48)
                import time
                SESSIONS[token] = {"user_id": user["id"], "expires": time.time() + SESSION_TTL_SECONDS}
                self.send_json(
                    HTTPStatus.OK,
                    {
                        "token": token,
                        "user": {
                            "id": user["id"],
                            "username": user["username"],
                            "display_name": user["display_name"],
                            "role": user["role"],
                            "approved": user["approved"],
                        },
                    },
                )
            except (json.JSONDecodeError, ValueError):
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Gecersiz istek"})
            return

        if parsed.path == "/api/messages":
            user = get_user_from_handler(self)
            if not user or not user["approved"]:
                self.send_json(HTTPStatus.FORBIDDEN, {"error": "Mesaj gonderme yetkiniz yok"})
                return
            try:
                body = self.read_json()
                content = str(body.get("content", "")).strip()
                if not content or len(content) > 2000:
                    self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Mesaj 1-2000 karakter olmali"})
                    return
                with db() as connection:
                    cursor = connection.execute(
                        "INSERT INTO messages(user_id, content) VALUES (?, ?)",
                        (user["id"], content),
                    )
                    message_id = cursor.lastrowid
                    row = connection.execute(
                        "SELECT m.id, m.content, m.created_at, u.display_name, u.username, u.role "
                        "FROM messages m JOIN users u ON u.id = m.user_id WHERE m.id = ?",
                        (message_id,),
                    ).fetchone()
                self.send_json(HTTPStatus.CREATED, {"message": dict(row)})
            except (json.JSONDecodeError, ValueError):
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Gecersiz istek"})
            return

        self.send_json(HTTPStatus.NOT_FOUND, {"error": "Adres bulunamadi"})


    def do_PATCH(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/api/users/") and parsed.path.count("/") == 3:
            user = get_user_from_handler(self)
            if not user or user["role"] != "admin":
                self.send_json(HTTPStatus.FORBIDDEN, {"error": "Yonetici yetkisi gerekir"})
                return
            try:
                user_id = int(parsed.path.rsplit("/", 1)[1])
                body = self.read_json()
                approved = 1 if body.get("approved") else 0
                with db() as connection:
                    connection.execute("UPDATE users SET approved = ? WHERE id = ? AND role != 'admin'", (approved, user_id))
                self.send_json(HTTPStatus.OK, {"approved": bool(approved)})
            except (ValueError, json.JSONDecodeError):
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Gecersiz istek"})
            return
        self.send_json(HTTPStatus.NOT_FOUND, {"error": "Adres bulunamadi"})


def main():
    initialize_database()
    server = ThreadingHTTPServer(("0.0.0.0", 8765), AppHandler)
    print("35 in 1 sunucusu: http://localhost:8765")
    server.serve_forever()


if __name__ == "__main__":
    main()
