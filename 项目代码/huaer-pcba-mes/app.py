"""简单的 Flask JSON 接口示例。"""

from datetime import datetime

from flask import Flask, jsonify, request

app = Flask(__name__)


@app.get("/")
def index():
    """根路径：返回基础 JSON。"""
    return jsonify(
        {
            "code": 0,
            "message": "ok",
            "data": {
                "service": "flask-json-api",
                "time": datetime.now().isoformat(timespec="seconds"),
            },
        }
    )


@app.get("/api/health")
def health():
    """健康检查接口。"""
    return jsonify({"code": 0, "message": "ok", "data": {"status": "healthy"}})


@app.post("/api/echo")
def echo():
    """回显请求体中的 JSON。"""
    payload = request.get_json(silent=True) or {}
    return jsonify({"code": 0, "message": "ok", "data": payload})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
