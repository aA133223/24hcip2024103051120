"""视图层：JSON 接口（消息轮询、发送、在线列表、历史翻页）。只调服务层。"""

import functools

from flask import Blueprint, jsonify, request

from app.config import Config
from app.services import auth_service, chat_service, persistence_service, status_service
from app.services.errors import ServiceError

bp = Blueprint("api", __name__, url_prefix="/api")


def _error(exc):
    body = {"ok": False, "error": exc.message, "code": exc.code}
    body.update(exc.extra)
    return jsonify(body), exc.status


def _guard(view):
    """统一兜底：业务异常按原状态码返回，存储异常返回 503。"""

    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        try:
            return view(*args, **kwargs)
        except ServiceError as exc:
            return _error(exc)
        except Exception:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "存储不可用，请稍后再试",
                        "code": "storage_unavailable",
                    }
                ),
                503,
            )

    return wrapper


def _current_nickname():
    token = request.cookies.get(Config.COOKIE_NAME)
    nickname = auth_service.resolve_token(token)
    if nickname is None:
        raise ServiceError("登录已失效，请重新登录", status=401, code="unauthorized")
    return nickname


@bp.route("/messages", methods=["GET"])
@_guard
def messages():
    nickname = _current_nickname()
    chat_service.heartbeat(nickname)
    items = chat_service.recent(Config.PAGE_SIZE)
    online = chat_service.online_snapshot()
    return jsonify(
        {
            "ok": True,
            "messages": items,
            "online": online,
            "online_count": len(online),
            "degraded": status_service.degraded_message(),
        }
    )


@bp.route("/send", methods=["POST"])
@_guard
def send():
    nickname = _current_nickname()
    payload = request.get_json(silent=True) or {}
    message = chat_service.send(nickname, payload.get("content", ""))
    chat_service.heartbeat(nickname)
    return jsonify({"ok": True, "message": message})


@bp.route("/online", methods=["GET"])
@_guard
def online():
    _current_nickname()
    members = chat_service.online_snapshot()
    return jsonify({"ok": True, "online": members, "online_count": len(members)})


@bp.route("/history", methods=["GET"])
@_guard
def history():
    """历史翻页：只走 MySQL，按主键游标向前翻，每页 PAGE_SIZE 条。"""
    _current_nickname()

    before = request.args.get("before", type=int)
    before_idem = request.args.get("before_idem")
    try:
        if before is None and before_idem:
            before = persistence_service.message_id_by_idem(before_idem)
            if before is None:
                # 热窗口最旧一条尚未归档，暂不翻页，避免与首屏重复
                return jsonify(
                    {
                        "ok": True,
                        "messages": [],
                        "pending": True,
                        "reached_end": False,
                        "next_before": None,
                    }
                )
        rows = persistence_service.history_before(before, Config.PAGE_SIZE)
        oldest = persistence_service.oldest_message_id()
    except Exception:
        return (
            jsonify(
                {
                    "ok": False,
                    "error": "历史消息暂不可用（MySQL 不可用）",
                    "code": "history_unavailable",
                }
            ),
            503,
        )

    items = []
    for row in rows:
        item = persistence_service.format_message_row(row)
        item["id"] = row["id"]
        items.append(item)

    reached_end = (not items) or (oldest is not None and items[-1]["id"] <= oldest)
    return jsonify(
        {
            "ok": True,
            "messages": items,
            "pending": False,
            "reached_end": reached_end,
            "next_before": items[-1]["id"] if items else None,
        }
    )
