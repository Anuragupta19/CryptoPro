import time
import requests
from config import get_db_connection
from datetime import datetime

API = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum,cardano&vs_currencies=usd"
mapping = {
    "bitcoin": "bitcoin",
    "ethereum": "ethereum",
    "cardano": "cardano"
}

def get_asset_ids():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT asset_id, symbol FROM assets")
    result = cursor.fetchall()
    cursor.close(); conn.close()
    return {symbol: asset_id for (asset_id, symbol) in result}

asset_ids = get_asset_ids()

while True:
    try:
        response = requests.get(API).json()
        print("API Response:", response)

        # Validate response
        if "error" in response or response == {}:
            print("API Error:", response)
            time.sleep(10)
            continue

        conn = get_db_connection()
        cursor = conn.cursor()

        for coin, symbol in mapping.items():
            if coin not in response:
                print("Missing coin in response:", coin)
                continue

            price = response[coin].get("usd")
            if price is None:
                print("No USD price for:", coin)
                continue

            cursor.execute(
                "INSERT INTO market_prices (asset_id, price, timestamp) VALUES (%s,%s,%s)",
                (asset_ids[symbol], price, datetime.now())
            )

        conn.commit()
        cursor.close()
        conn.close()

    except Exception as e:
        print("Error occurred:", e)

    time.sleep(10)
