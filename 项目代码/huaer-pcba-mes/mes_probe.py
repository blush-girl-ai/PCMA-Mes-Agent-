"""MES 健康检查探针。

提供一个简单的 Flask 健康检查接口：
    GET /health -> {"status": "ok", "service": "mes"}

启动方式：
    python mes_probe.py
"""

import os

from flask import Flask, jsonify

app = Flask(__name__)


@app.get("/health")
def health():
    """健康检查接口。"""
    return jsonify({"status": "ok", "service": "mes"}), 200


if __name__ == "__main__":
    port = int(os.getenv("MES_PROBE_PORT", "5001"))
    app.run(host="0.0.0.0", port=port)
