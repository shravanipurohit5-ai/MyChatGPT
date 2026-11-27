
from backend.app.database.connection import Base, engine

# Import models so SQLAlchemy registers all tables
from backend.app.database.models import User, Conversation, Message


def create_tables():
    try:
        Base.metadata.create_all(bind=engine)

        print("MySQL tables created successfully!")

        print("Available tables:")
        for table_name in Base.metadata.tables.keys():
            print(f"- {table_name}")

    except Exception as e:
        print(f"Database initialization failed: {e}")


if __name__ == "__main__":
    create_tables()
