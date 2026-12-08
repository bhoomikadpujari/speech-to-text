
import os
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv

# Project directory
BASE_DIR = Path(__file__).resolve().parent

# Load environment variables
load_dotenv(BASE_DIR / ".env")


def get_connection():

    try:
        # Read database configuration
        ssl_ca = os.getenv("DB_SSL_CA", "certs/isrgrootx1.pem")
        ssl_ca_path = Path(ssl_ca)

        if not ssl_ca_path.is_absolute():
            ssl_ca_path = BASE_DIR / ssl_ca_path

        if not ssl_ca_path.is_file():
            raise FileNotFoundError(
                f"CA certificate not found: {ssl_ca_path}"
            )

        connection = mysql.connector.connect(
            host=os.getenv("DB_HOST"),
            port=int(os.getenv("DB_PORT", "4000")),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME"),

            # Secure TLS connection
            ssl_ca=str(ssl_ca_path),
            ssl_verify_cert=True,
            ssl_verify_identity=True,

            connection_timeout=15
        )

        print("TiDB Cloud connection successful!")

        return connection

    except Exception as error:

        print("Database connection failed:", error)

        return None

