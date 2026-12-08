"""视图层：登录与登出。只做渲染、Cookie 下发与表单提示，不接触任何存储客户端。"""

from flask import Blueprint, make_response, redirect, render_template, request

from app.config import Config
from app.services import auth_service
from app.services.errors import ServiceError

bp = Blueprint("auth", __name__)

CHAT_PATH = "/chat"


def _client_ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "")


@bp.route("/")
def index():
    token = request.cookies.get(Config.COOKIE_NAME)
    if auth_service.resolve_token(token):
        return redirect(CHAT_PATH)
    return redirect("/login")


@bp.route("/login", methods=["GET"])
def login_page():
    return render_template("login.html", error=None)


@bp.route("/login", methods=["POST"])
def login_submit():
    try:
        _, token = auth_service.login(request.form.get("nickname", ""), _client_ip())
    except ServiceError as exc:
        return render_template("login.html", error=exc.message), exc.status

    resp = make_response(redirect(CHAT_PATH))
    # Cookie 只存令牌，不存昵称
    resp.set_cookie(
        Config.COOKIE_NAME,
        token,
        max_age=Config.SESSION_TTL,
        httponly=True,
        samesite="Lax",
    )
    return resp


@bp.route("/logout", methods=["GET", "POST"])
def logout():
    token = request.cookies.get(Config.COOKIE_NAME)
    auth_service.logout(token, _client_ip())
    resp = make_response(redirect("/login"))
    resp.delete_cookie(Config.COOKIE_NAME)
    return resp
