"""视图层：聊天室页面。只做渲染与 Cookie 读取，不接触任何存储客户端。"""

from flask import Blueprint, redirect, render_template, request

from app.config import Config
from app.services import auth_service, chat_service

bp = Blueprint("chat", __name__)


@bp.route("/chat")
def room():
    token = request.cookies.get(Config.COOKIE_NAME)
    nickname = auth_service.resolve_token(token)
    if nickname is None:
        return redirect("/login")

    chat_service.heartbeat(nickname)
    messages = chat_service.recent(Config.PAGE_SIZE)
    online = chat_service.online_snapshot()
    return render_template(
        "chat.html",
        nickname=nickname,
        messages=messages,
        online=online,
        max_len=Config.MAX_CONTENT_LEN,
    )
