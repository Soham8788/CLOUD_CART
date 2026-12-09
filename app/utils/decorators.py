from functools import wraps
from flask import abort
from flask_login import current_user, login_required


def admin_required(view_function):
    @wraps(view_function)
    @login_required
    def decorated_view(*args, **kwargs):
        if current_user.status != "active":
            abort(403)

        if current_user.role != "admin":
            abort(403)

        return view_function(*args, **kwargs)

    return decorated_view
