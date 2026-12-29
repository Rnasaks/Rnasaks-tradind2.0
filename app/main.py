from fastapi import FastAPI
from app.webhook import router
from app.db import connect

app = FastAPI(title="RNASAKS Spot Intelligence", version="0.1.0")
app.include_router(router)

@app.on_event("startup")
def startup():
    con=connect(); con.close()

@app.get("/health")
def health():
    return {"status":"ok","mode":"STRICT_ANALYSIS_ONLY","execution":False}
