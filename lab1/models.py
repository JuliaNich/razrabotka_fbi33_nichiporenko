from sqlalchemy import Column, Integer, DateTime, String
from db import Base

class Visit(Base): 
    __tablename__ = "visits"

    id = Column(Integer, primary_key=True)
    time = Column(DateTime, nullable=False)
    ip = Column(String(45), nullable=False)