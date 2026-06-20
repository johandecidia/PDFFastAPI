from fastapi import FastAPI

app = FastAPI(title="PDF Purchase Order Extractor")


@app.get("/")
async def root():
    return {"service": "pdf-purchase-order-extractor", "status": "ok"}


@app.get("/health")
async def health():
    return {"status": "ok"}
