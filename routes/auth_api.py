from flask import Blueprint, jsonify, request
from werkzeug.security import generate_password_hash, check_password_hash

from utils.db_helper import get_db_connection

auth_bp = Blueprint("auth_bp", __name__)


def _normalize_genres(raw):
    if raw is None:
        return ""
    if isinstance(raw, list):
        return ",".join([str(x).strip() for x in raw if str(x).strip()])
    return str(raw).strip()


@auth_bp.route("/api/auth/register", methods=["POST"])
def register():
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", "")).strip()
    favorite_genres = _normalize_genres(payload.get("favorite_genres", ""))

    if len(username) < 3:
        return jsonify({"code": 400, "msg": "用户名至少 3 位"}), 400
    if len(password) < 6:
        return jsonify({"code": 400, "msg": "密码至少 6 位"}), 400

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id FROM users WHERE username=%s", (username,))
            if cursor.fetchone():
                return jsonify({"code": 409, "msg": "用户名已存在"}), 409

            pwd_hash = generate_password_hash(password)
            cursor.execute(
                "INSERT INTO users (username, password_hash, favorite_genres) VALUES (%s, %s, %s)",
                (username, pwd_hash, favorite_genres),
            )
            conn.commit()
            user_id = cursor.lastrowid
            return jsonify(
                {
                    "code": 200,
                    "msg": "注册成功",
                    "data": {
                        "id": user_id,
                        "username": username,
                        "favorite_genres": favorite_genres,
                    },
                }
            )
    finally:
        conn.close()


@auth_bp.route("/api/auth/login", methods=["POST"])
def login():
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", "")).strip()

    if not username or not password:
        return jsonify({"code": 400, "msg": "缺少用户名或密码"}), 400

    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, username, password_hash, favorite_genres FROM users WHERE username=%s", (username,))
            user = cursor.fetchone()
            if not user or not check_password_hash(user["password_hash"], password):
                return jsonify({"code": 401, "msg": "用户名或密码错误"}), 401

            return jsonify(
                {
                    "code": 200,
                    "msg": "登录成功",
                    "data": {
                        "id": user["id"],
                        "username": user["username"],
                        "favorite_genres": user.get("favorite_genres") or "",
                    },
                }
            )
    finally:
        conn.close()
