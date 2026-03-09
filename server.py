#!/usr/bin/env python3
"""
IPQS API Key Pool — 多 key 轮询代理
对外暴露和 ipqualityscore.com 完全一样的接口，后台多个 key 轮询
"""

import json
import time
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from pathlib import Path

CONFIG_PATH = Path(__file__).parent / "config.json"
DEFAULT_PORT = 8066

# ─── Key Pool ────────────────────────────────────────────────────

class KeyPool:
    def __init__(self):
        self.keys = []
        self.index = 0
        self.lock = threading.Lock()
        self.stats = {}  # key -> {ok, fail, last_used}
        self.load_keys()

    def load_keys(self):
        if CONFIG_PATH.exists():
            cfg = json.loads(CONFIG_PATH.read_text())
            self.keys = cfg.get("keys", [])
            self.auth_token = cfg.get("auth_token", "")
        else:
            self.keys = []
            self.auth_token = ""
        # 初始化统计
        for k in self.keys:
            if k not in self.stats:
                self.stats[k] = {"ok": 0, "fail": 0, "last_used": 0}

    def next_key(self):
        with self.lock:
            if not self.keys:
                return None
            key = self.keys[self.index % len(self.keys)]
            self.index += 1
            self.stats[key]["last_used"] = time.time()
            return key

    def report(self, key, success):
        with self.lock:
            if key in self.stats:
                if success:
                    self.stats[key]["ok"] += 1
                else:
                    self.stats[key]["fail"] += 1

    def get_stats(self):
        with self.lock:
            return {
                "total_keys": len(self.keys),
                "keys": {
                    k[:8] + "...": v for k, v in self.stats.items()
                }
            }

pool = KeyPool()

# ─── HTTP Handler ────────────────────────────────────────────────

class ProxyHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        # 静默日志，不刷屏
        pass

    def check_auth(self):
        """如果配置了 auth_token，检查请求头或查询参数"""
        if not pool.auth_token:
            return True
        # 检查 header
        auth = self.headers.get("Authorization", "")
        if auth == f"Bearer {pool.auth_token}":
            return True
        # 检查 query param
        if f"token={pool.auth_token}" in self.path:
            return True
        return False

    def do_GET(self):
        if not self.check_auth():
            self.send_json(401, {"error": "Unauthorized"})
            return

        # 管理接口
        if self.path == "/pool/stats":
            self.send_json(200, pool.get_stats())
            return

        if self.path == "/pool/reload":
            pool.load_keys()
            self.send_json(200, {"message": "Reloaded", "total_keys": len(pool.keys)})
            return

        # 代理 IPQS 请求
        # 官方格式: /api/json/ip/{KEY}/{IP}?params
        # 我们接受: /api/json/ip/{IP}?params （自动填 key）
        # 也兼容:  /api/json/ip/{KEY}/{IP}?params （忽略传入的 key，用池里的）
        # 不传 IP:  /api/json/ip 或 /api/json/ip/ → 用客户端真实 IP

        path = self.path
        if path.startswith("/api/json/ip"):
            self.proxy_ip_check(path)
        elif path.startswith("/api/json/email/"):
            self.proxy_generic(path, "email")
        elif path.startswith("/api/json/phone/"):
            self.proxy_generic(path, "phone")
        elif path.startswith("/api/json/url/"):
            self.proxy_generic(path, "url")
        else:
            self.send_json(404, {"error": "Not found. Use /api/json/ip/{IP}"})

    def get_client_ip(self):
        """获取客户端真实 IP（支持反代 X-Forwarded-For）"""
        xff = self.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()
        xri = self.headers.get("X-Real-IP", "")
        if xri:
            return xri.strip()
        return self.client_address[0]

    def proxy_ip_check(self, path):
        # 解析路径
        parts = path.split("?", 1)
        url_path = parts[0]
        query = parts[1] if len(parts) > 1 else ""

        segments = url_path.rstrip("/").split("/")
        # /api/json/ip -> ["", "api", "json", "ip"] = 4 segments → 用客户端 IP
        # /api/json/ip/{IP} -> 5 segments
        # /api/json/ip/{KEY}/{IP} -> 6 segments

        if len(segments) == 6:
            ip = segments[5]
        elif len(segments) == 5:
            ip = segments[4]
        elif len(segments) <= 4:
            ip = self.get_client_ip()
        else:
            self.send_json(400, {"error": "Invalid path. Use /api/json/ip/{IP}"})
            return

        key = pool.next_key()
        if not key:
            self.send_json(503, {"error": "No API keys available"})
            return

        # 构造官方 URL
        upstream = f"https://ipqualityscore.com/api/json/ip/{key}/{ip}"
        if query:
            upstream += f"?{query}"

        self.do_upstream(upstream, key)

    def proxy_generic(self, path, endpoint):
        parts = path.split("?", 1)
        url_path = parts[0]
        query = parts[1] if len(parts) > 1 else ""

        segments = url_path.rstrip("/").split("/")
        if len(segments) >= 5:
            target = segments[4]
        elif len(segments) == 4:
            target = segments[3]
        else:
            self.send_json(400, {"error": f"Invalid path for /{endpoint}"})
            return

        key = pool.next_key()
        if not key:
            self.send_json(503, {"error": "No API keys available"})
            return

        upstream = f"https://ipqualityscore.com/api/json/{endpoint}/{key}/{target}"
        if query:
            upstream += f"?{query}"

        self.do_upstream(upstream, key)

    def do_upstream(self, url, key):
        try:
            req = Request(url, headers={"User-Agent": "ipqs-pool/1.0"})
            resp = urlopen(req, timeout=15)
            data = resp.read()
            pool.report(key, True)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("X-Pool-Key", key[:8] + "...")
            self.end_headers()
            self.wfile.write(data)
        except HTTPError as e:
            pool.report(key, False)
            body = e.read().decode("utf-8", errors="ignore")
            self.send_response(e.code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode())
        except Exception as e:
            pool.report(key, False)
            self.send_json(502, {"error": str(e)})

    def send_json(self, code, obj):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(obj, ensure_ascii=False).encode())

# ─── Main ────────────────────────────────────────────────────────

def main():
    if not CONFIG_PATH.exists():
        # 创建默认配置
        default = {
            "keys": [],
            "auth_token": "",
            "port": DEFAULT_PORT
        }
        CONFIG_PATH.write_text(json.dumps(default, indent=2))
        print(f"⚠️  请先在 {CONFIG_PATH} 中添加 IPQS API keys")
        return

    cfg = json.loads(CONFIG_PATH.read_text())
    port = cfg.get("port", DEFAULT_PORT)

    if not pool.keys:
        print("⚠️  config.json 中没有 keys，请添加后重启")
        return

    server = HTTPServer(("0.0.0.0", port), ProxyHandler)
    print(f"🔑 IPQS Pool 启动 | 端口 {port} | {len(pool.keys)} 个 key")
    print(f"📡 接口: http://localhost:{port}/api/json/ip/{{IP}}")
    print(f"📊 统计: http://localhost:{port}/pool/stats")
    print(f"🔄 重载: http://localhost:{port}/pool/reload")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n停止")
        server.server_close()

if __name__ == "__main__":
    main()
