
import os
import pymysql
from pymysql.cursors import DictCursor
from dotenv import load_dotenv
from pymysql.err import MySQLError

load_dotenv()

DB_CONFIG = {
    "host": os.getenv("DB_HOST"),
    "port": int(os.getenv("DB_PORT", 3306)),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "database": os.getenv("DB_NAME"),
    "charset": "utf8mb4",
    "cursorclass": DictCursor,
    "connect_timeout": 10,
    "read_timeout": 30,
    "write_timeout": 30,
    "autocommit": False
}


def get_db_connection():
    """Create a direct connection to Amazon RDS MySQL."""
    try:
        return pymysql.connect(**DB_CONFIG)
    except MySQLError:
        raise


def test_db_connection():
    """Verify the CloudCart RDS connection."""
    connection = None

    try:
        connection = get_db_connection()

        with connection.cursor() as cursor:
            cursor.execute("SELECT VERSION() AS version")
            result = cursor.fetchone()

            cursor.execute("SELECT DATABASE() AS db_name")
            database = cursor.fetchone()

        return {
            "status": "connected",
            "mysql_version": result["version"],
            "database": database["db_name"]
        }

    finally:
        if connection:
            connection.close()
