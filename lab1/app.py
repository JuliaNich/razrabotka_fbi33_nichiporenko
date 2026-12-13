from flask import Flask, request
from datetime import datetime

from db import Base, engine, SessionLocal
from models import Visit

app = Flask(__name__)

Base.metadata.create_all(bind=engine)

@app.route("/hello")
def hello():
    now = datetime.now()
    client_ip = request.remote_addr
    db = SessionLocal()
    try:
        visit = Visit(time=now, ip=client_ip)
        db.add(visit)
        db.commit()
    finally: 
        db.close()        
    
    return "Hello", 200

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)