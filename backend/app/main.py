from fastapi import FastAPI

app = FastAPI()

@app.get("/v1/health")
def get_health() -> dict[str, bool]:
    return {"ready": True}