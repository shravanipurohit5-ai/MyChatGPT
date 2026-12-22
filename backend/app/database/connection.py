
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, URL
from sqlalchemy.orm import DeclarativeBase, sessionmaker


# Load environment variables
load_dotenv()


# Database configuration
# Preferred in the cloud: a single DATABASE_URL provided by the host
# (e.g. mysql+pymysql://user:password@host:port/dbname).
# Locally, the DB_* variables below are used exactly as before.
_database_url_env = os.getenv("DATABASE_URL")

if _database_url_env:
    if _database_url_env.startswith("mysql://"):
        _database_url_env = "mysql+pymysql://" + _database_url_env[len("mysql://"):]
    DATABASE_URL = _database_url_env
else:
    DATABASE_URL = URL.create(
        drivername="mysql+pymysql",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME")
    )


# Create database engine
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=1800,
    echo=False
)


# Create database session
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


# Base class for database models
class Base(DeclarativeBase):
    pass


# Database dependency
def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
