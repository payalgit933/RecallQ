
import os
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv


# Load the .env file from the backend folder
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)


def get_connection(password=None):
    try:
        if password is None:
            password = os.getenv("RECALLQ_DB_PASSWORD")

        if not password:
            print("MySQL password is not configured.")
            return None

        connection = mysql.connector.connect(
            host="localhost",
            user="root",
            password=password,
            database="recallq_db"
        )

        return connection

    except mysql.connector.Error as error:
        print("MySQL connection error:", error)
        return None
