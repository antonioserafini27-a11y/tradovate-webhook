from flask import Flask, request, jsonify
import json
import os
import requests

app = Flask(__name__)

# === Tradovate API Credentials ===
TRADOVATE_CLIENT_ID = os.environ.get("TRADOVATE_CLIENT_ID")
TRADOVATE_USERNAME = os.environ.get("TRADOVATE_USERNAME")
TRADOVATE_PASSWORD = os.environ.get("TRADOVATE_PASSWORD")
TRADOVATE_DEMO = True  # set to False for live trading

# === Global Token Cache ===
auth_token = None
account_id = None

# === Auth Function ===
def authenticate():
    global auth_token, account_id

    host = "https://demo.tradovateapi.com" if TRADOVATE_DEMO else "https://live.tradovateapi.com"
    url = f"{host}/auth/accesstokenrequest"

    payload = {
        "name": TRADOVATE_USERNAME,
        "password": TRADOVATE_PASSWORD,
        "appId": TRADOVATE_CLIENT_ID,
        "appVersion": "1.0",
        "cid": TRADOVATE_CLIENT_ID,
        "sec": "",
        "deviceId": "tradingview-webhook-bot"
    }

    res = requests.post(url, json=payload)
    res.raise_for_status()
    data = res.json()
    auth_token = data['accessToken']

    # Get Account ID
    headers = {"Authorization": f"Bearer {auth_token}"}
    account_res = requests.get(f"{host}/account/list", headers=headers)
    account_res.raise_for_status()
    accounts = account_res.json()
    account_id = accounts[0]['id']

# === Trade Execution ===
def place_trade(side, symbol, quantity):
    if not auth_token:
        authenticate()

    host = "https://demo.tradovateapi.com" if TRADOVATE_DEMO else "https://live.tradovateapi.com"
    headers = {"Authorization": f"Bearer {auth_token}"}

    order = {
        "accountId": account_id,
        "action": side,
        "symbol": symbol,
        "orderQty": quantity,
        "orderType": "Market",
        "timeInForce": "Day"
    }

    order_res = requests.post(f"{host}/order/placeorder", json=order, headers=headers)
    order_res.raise_for_status()
    return order_res.json()

# === Webhook Route ===
def parse_text_payload(text):
    payload = {"intent": None, "side": None, "symbol": None, "quantity": None}
    if not text:
        return payload
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        upper_line = line.upper()
        if upper_line in {"ENTRY", "EXIT"}:
            payload["intent"] = upper_line
            continue
        if line.lower().startswith("side:"):
            payload["side"] = line.split(":", 1)[1].strip().upper()
            continue
        if line.lower().startswith("symbol:"):
            payload["symbol"] = line.split(":", 1)[1].strip()
            continue
        if line.lower().startswith(("quantity:", "qty:")):
            qty_value = line.split(":", 1)[1].strip()
            try:
                payload["quantity"] = int(float(qty_value))
            except ValueError:
                pass
    return payload


def normalize_action(action, intent=None, side=None):
    if action:
        normalized = str(action).strip().upper()
        if normalized in {"BUY", "SELL"}:
            return normalized
        if normalized in {"LONG", "SHORT"}:
            return "BUY" if normalized == "LONG" else "SELL"
        if normalized in {"EXIT", "CLOSE"} and side in {"LONG", "SHORT"}:
            return "SELL" if side == "LONG" else "BUY"
    if intent == "EXIT" and side in {"LONG", "SHORT"}:
        return "SELL" if side == "LONG" else "BUY"
    if intent == "ENTRY" and side in {"LONG", "SHORT"}:
        return "BUY" if side == "LONG" else "SELL"
    return None


def parse_request_payload():
    data = request.get_json(silent=True)
    if isinstance(data, dict):
        return data

    body_text = request.get_data(as_text=True).strip()
    if not body_text:
        return {}

    try:
        parsed = json.loads(body_text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    return parse_text_payload(body_text)


@app.route("/webhook", methods=["POST"])
def webhook():
    data = parse_request_payload()

    action = data.get("action")
    intent = data.get("intent")
    side = data.get("side")
    symbol = data.get("symbol")
    quantity = data.get("quantity", 1)

    normalized_action = normalize_action(action, intent=intent, side=side)

    if normalized_action and symbol:
        try:
            result = place_trade(normalized_action, symbol, quantity)
            return jsonify({"status": "success", "order": result})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500
    else:
        return jsonify({"status": "error", "message": "Missing or unrecognized 'action'/'symbol'"}), 400

# === Run App ===
app.run(host='0.0.0.0', port=8080)
