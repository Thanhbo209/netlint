from fastapi import FastAPI

app = FastAPI()


# Dev D02: endpoint này chỉ xác nhận API phản hồi. Dùng lab/verify.py để kiểm tra lab.
@app.get("/v1/health")
def get_health() -> dict[str, bool]:
    return {"ready": True}
