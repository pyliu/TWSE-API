from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import requests
from datetime import datetime
import urllib3
import time
import threading

# === 關閉 SSL 警告（TWSE 憑證問題）===
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = FastAPI(title="Taiwan Stock Price API")

# === CORS ===
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# === HTTP Session ===
session = requests.Session()
session.verify = False
session.headers.update({
    "User-Agent": "Mozilla/5.0"
})

# ======================
# Cache 設定
# ======================
CACHE_TTL = 10  # 秒
cache_lock = threading.Lock()
cache = {}
# cache 結構:
# {
#   "00937B": {
#       "data": {...},
#       "expire": 1700000000.0
#   }
# }

# === 安全轉型 ===
def parse_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None

def parse_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def get_from_cache(stock_id: str):
    now = time.time()
    with cache_lock:
        item = cache.get(stock_id)
        if not item:
            return None
        if item["expire"] < now:
            del cache[stock_id]
            return None
        return item["data"]


def set_cache(stock_id: str, data: dict):
    with cache_lock:
        cache[stock_id] = {
            "data": data,
            "expire": time.time() + CACHE_TTL
        }

# real world test url: http://127.0.0.1:8000/api/stock/price/00981A
@app.get("/api/stock/price/{stock_id}")
def get_stock_price(stock_id: str):
    stock_id = stock_id.upper()

    # === 先檢查 cache ===
    cached = get_from_cache(stock_id)
    if cached:
        return {
            **cached,
            "cached": True
        }

    url = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"

    ex = "tse"
    if stock_id.startswith("8"):
        ex = "otc"

    params = {"ex_ch": f"{ex}_{stock_id}.tw"}

    try:
        r = session.get(url, params=params, timeout=5)
        data = r.json()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    if not data.get("msgArray"):
        raise HTTPException(status_code=404, detail="Stock not found")

    stock = data["msgArray"][0]

    name = (
        stock.get("n")
        or stock.get("nf")
        or stock.get("name")
        or stock_id
    )

    result = {
        "stock_id": stock_id,
        "name": name,
        "price": parse_float(stock.get("z")),
        "open": parse_float(stock.get("o")),
        "high": parse_float(stock.get("h")),
        "low": parse_float(stock.get("l")),
        "volume": parse_int(stock.get("v")),
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    # === 存 cache ===
    set_cache(stock_id, result)

    return {
        **result,
        "cached": False
    }
