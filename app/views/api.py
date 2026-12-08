"""视图层：JSON 接口（消息轮询、发送、在线列表）。只调服务层。"""

from flask import Blueprint, jsonify, request

from app.config import Config
from app.services import auth_service, chat_service
from app.services.errors import ServiceError

bp = Blueprint("api", __name__, url_prefix="/api")


def _error(exc):
    body = {"ok": False, "error": exc.message, "code": exc.code}
    body.update(exc.extra)
    return jsonify(body), exc.status


def _current_nickname():
    token = request.cookies.get(Config.COOKIE_NAME)
    nickname = auth_service.resolve_token(token)
    if nickname is None:
        raise ServiceError("登录已失效，请重新登录", status=401, code="unauthorized")
    return nickname


@bp.route("/messages", methods=["GET"])
def messages():
    try:
        nickname = _current_nickname()
    except ServiceError as exc:
        return _error(exc)

    chat_service.heartbeat(nickname)
    items = chat_service.recent(Config.PAGE_SIZE)
    online = chat_service.online_snapshot()
    return jsonify(
        {
            "ok": True,
            "messages": items,
            "online": online,
            "online_count": len(online),
        }
    )


@bp.route("/send", methods=["POST"])
def send():
    try:
        nickname = _current_nickname()
    except ServiceError as exc:
        return _error(exc)

    payload = request.get_json(silent=True) or {}
    try:
        message = chat_service.send(nickname, payload.get("content", ""))
    except ServiceError as exc:
        return _error(exc)

    chat_service.heartbeat(nickname)
    return jsonify({"ok": True, "message": message})


@bp.route("/online", methods=["GET"])
def online():
    try:
        _current_nickname()
    except ServiceError as exc:
        return _error(exc)

    members = chat_service.online_snapshot()
    return jsonify({"ok": True, "online": members, "online_count": len(members)})
