
from flask_login import UserMixin
from database import get_db_connection


class User(UserMixin):
    def __init__(self, user_data):
        self.id = str(user_data["id"])
        self.full_name = user_data["full_name"]
        self.email = user_data["email"]
        self.password_hash = user_data["password_hash"]
        self.role = user_data["role"]
        self.status = user_data["status"]


def load_user_by_id(user_id):
    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, full_name, email,
                       password_hash, role, status
                FROM users
                WHERE id = %s AND status = 'active'
                """,
                (user_id,)
            )

            user_data = cursor.fetchone()

        if user_data:
            return User(user_data)

        return None

    finally:
        if connection:
            connection.close()
