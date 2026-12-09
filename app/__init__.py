
import os
from flask import Flask
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from dotenv import load_dotenv

load_dotenv()

login_manager = LoginManager()
csrf = CSRFProtect()


def create_app():
    app = Flask(__name__)

    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SECURE"] = False
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    login_manager.init_app(app)
    csrf.init_app(app)

    login_manager.login_view = "main.login"
    login_manager.login_message_category = "info"

    from app.models import load_user_by_id

    @login_manager.user_loader
    def load_user(user_id):
        return load_user_by_id(user_id)

    from app.routes.main import main_bp
    app.register_blueprint(main_bp)

    from app.routes.cart import cart_bp
    app.register_blueprint(cart_bp)

    from app.routes.checkout import checkout_bp
    app.register_blueprint(checkout_bp)

    from app.routes.admin import admin_bp
    app.register_blueprint(admin_bp)

    return app
