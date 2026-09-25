import os 
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker,declarative_base
from sqlalchemy.engine import URL

load_dotenv()

DB_USER = os.getenv ("DB_USER")
DB_PASSWORD = os.getenv ("DB_PASSWORD")
DB_NAME = os.getenv ("DB_NAME")
DB_HOST = os.getenv ("DB_HOST")
DB_PORT = os.getenv ("DB_PORT")

DATABASE_URL = URL.create (
    drivername="postgresql+psycopg2",
    username=DB_USER,
    password=DB_PASSWORD,
    database=DB_NAME,
    host=DB_HOST,
    port=DB_PORT,
    )

engine = create_engine(DATABASE_URL)

SessionLocal = sessionmaker(bind=engine, 
autoflush=False, autocommit=False)

Base = declarative_base()