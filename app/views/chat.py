"""视图层：聊天室页面。只做渲染与 Cookie 读取，不接触任何存储客户端。"""

from flask import Blueprint, redirect, render_template, request

from app.config import Config
from app.services import auth_service, chat_service, status_service

bp = Blueprint("chat", __name__)


@bp.route("/chat")
def room():
    token = request.cookies.get(Config.COOKIE_NAME)
    try:
        nickname = auth_service.resolve_token(token)
        if nickname is None:
            return redirect("/login")
        chat_service.heartbeat(nickname)
        messages = chat_service.recent(Config.PAGE_SIZE)
        online = chat_service.online_snapshot()
    except Exception:
        # 实时缓存不可用：会话与热窗口都读不到，回到登录页并提示
        return render_template("login.html", error="实时缓存不可用，请稍后再试"), 503

    return render_template(
        "chat.html",
        nickname=nickname,
        messages=messages,
        online=online,
        max_len=Config.MAX_CONTENT_LEN,
        degraded=status_service.degraded_message(),
    )
