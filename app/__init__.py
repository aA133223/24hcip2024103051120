from flask import Flask

from app.config import Config


def create_app():
    """应用工厂：只负责装配，存储访问全部下沉到服务层。"""
    app = Flask(__name__)
    app.config.from_object(Config)

    from app.views import auth

    app.register_blueprint(auth.bp)

    return app
