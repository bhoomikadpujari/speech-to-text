
import mysql.connector
from dotenv import load_dotenv
import os

# Load environment variables
load_dotenv()

def get_connection():
    try:
        connection = mysql.connector.connect(
            host=os.getenv("DB_HOST"),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME")
        )

        print("MySQL connection successful!")
        return connection

    except mysql.connector.Error as error:
        print("Database connection failed:", error)
        return None
