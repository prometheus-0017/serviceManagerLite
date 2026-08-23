"""
Flask 主应用 - REST API + xuri-rpc-websocket 服务端。
"""
import asyncio
import json
import os
import threading
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from process_manager import ProcessManager

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

app = Flask(__name__)
CORS(app)

# 数据持久化文件
DATA_FILE = os.path.join(os.path.dirname(__file__), "services.json")
LOG_DIR = os.path.join(os.path.dirname(__file__), "logs")

pm = ProcessManager(log_dir=LOG_DIR)


# ---------------------------------------------------------------------------
# 持久化
# ---------------------------------------------------------------------------

def load_services():
    """从 JSON 文件加载服务配置。"""
    if not os.path.exists(DATA_FILE):
        return
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    for svc_data in data:
        svc = pm.create_service(
            name=svc_data["name"],
            command=svc_data["command"],
            working_dir=svc_data.get("working_dir", ""),
            port=svc_data.get("port"),
            categories=svc_data.get("categories"),
        )
        # 恢复时不自动启动进程，仅恢复配置


def save_services():
    """将服务配置保存到 JSON 文件。"""
    data = []
    for svc_dict in pm.get_all_services():
        data.append({
            "id": svc_dict["id"],
            "name": svc_dict["name"],
            "command": svc_dict["command"],
            "working_dir": svc_dict["working_dir"],
            "port": svc_dict.get("port"),
            "categories": svc_dict.get("categories", []),
        })
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# REST API
# ---------------------------------------------------------------------------

@app.route("/api/services", methods=["GET"])
def list_services():
    category = request.args.get("category")
    services = pm.get_all_services()
    if category:
        services = [s for s in services if category in s.get("categories", [])]
    return jsonify(services)


@app.route("/api/services", methods=["POST"])
def create_service():
    data = request.get_json()
    if not data or not data.get("name") or not data.get("command"):
        return jsonify({"error": "name 和 command 为必填项"}), 400
    svc = pm.create_service(
        name=data["name"],
        command=data["command"],
        working_dir=data.get("working_dir", ""),
        port=data.get("port"),
        categories=data.get("categories"),
    )
    save_services()
    return jsonify(svc), 201


@app.route("/api/services/<service_id>", methods=["GET"])
def get_service(service_id):
    svc = pm.get_service(service_id)
    if not svc:
        return jsonify({"error": "服务不存在"}), 404
    return jsonify(svc.to_dict())


@app.route("/api/services/<service_id>", methods=["PUT"])
def update_service(service_id):
    data = request.get_json()
    result = pm.update_service(service_id, data)
    if result is None:
        return jsonify({"error": "服务不存在"}), 404
    save_services()
    return jsonify(result)


@app.route("/api/services/<service_id>", methods=["DELETE"])
def delete_service(service_id):
    if not pm.delete_service(service_id):
        return jsonify({"error": "服务不存在"}), 404
    save_services()
    return jsonify({"ok": True})


@app.route("/api/services/<service_id>/start", methods=["POST"])
def start_service(service_id):
    result = pm.start_service(service_id)
    if result is None:
        return jsonify({"error": "服务不存在"}), 404
    return jsonify(result)


@app.route("/api/services/<service_id>/stop", methods=["POST"])
def stop_service(service_id):
    result = pm.stop_service(service_id)
    if result is None:
        return jsonify({"error": "服务不存在"}), 404
    return jsonify(result)


@app.route("/api/services/<service_id>/restart", methods=["POST"])
def restart_service(service_id):
    result = pm.restart_service(service_id)
    if result is None:
        return jsonify({"error": "服务不存在"}), 404
    return jsonify(result)


@app.route("/api/services/restart-stopped", methods=["POST"])
def restart_stopped_services():
    results = pm.restart_stopped_services()
    return jsonify({"restarted": len(results), "services": results})


@app.route("/api/services/restart-all", methods=["POST"])
def restart_all_services():
    results = pm.restart_all_services()
    return jsonify({"restarted": len(results), "services": results})


@app.route("/api/services/restart-batch", methods=["POST"])
def restart_batch():
    data = request.get_json() or {}
    ids = data.get("ids", [])
    results = pm.restart_by_ids(ids)
    return jsonify({"restarted": len(results), "services": results})


@app.route("/api/services/start-batch", methods=["POST"])
def start_batch():
    data = request.get_json() or {}
    ids = data.get("ids", [])
    results = pm.start_by_ids(ids)
    return jsonify({"started": len(results), "services": results})


@app.route("/api/services/<service_id>/open-dir", methods=["POST"])
def open_working_dir(service_id):
    svc = pm.get_service(service_id)
    if not svc:
        return jsonify({"error": "服务不存在"}), 404
    working_dir = svc.working_dir
    if not working_dir or not os.path.isdir(working_dir):
        return jsonify({"error": "工作目录不存在"}), 400
    os.startfile(working_dir)
    return jsonify({"ok": True})


@app.route("/api/services/<service_id>/logs", methods=["GET"])
def get_logs(service_id):
    lines = request.args.get("lines", 200, type=int)
    logs = pm.get_logs(service_id, lines)
    if logs is None:
        return jsonify({"error": "服务不存在"}), 404
    return jsonify({"logs": logs})


# ---------------------------------------------------------------------------
# xuri-rpc-websocket 服务端（后台线程）
# ---------------------------------------------------------------------------

class ServiceRPCObject:
    """暴露给被管理服务的 RPC 对象。"""

    def ping(self):
        return "pong"

    def report_status(self, service_id, status):
        svc = pm.get_service(service_id)
        if svc:
            svc.status = status
        return {"ok": True}


def run_ws_server():
    """在后台线程中运行 WebSocket RPC 服务端。"""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        from xuri_rpc_websocket import createServer

        async def _start():
            serve, ws_server, receiver = await createServer(
                "serviceManager", "localhost", 8765
            )
            print("[WebSocket RPC] 服务端已启动, 端口 8765")
            await serve(ServiceRPCObject())

        loop.run_until_complete(_start())
    except ImportError:
        print("[WebSocket RPC] xuri-rpc-websocket 未安装, 跳过启动")
    except Exception as e:
        print(f"[WebSocket RPC] 启动异常: {e}")
    finally:
        loop.close()


# ---------------------------------------------------------------------------
# 静态文件服务（前端构建产物）
# ---------------------------------------------------------------------------

@app.route("/")
def serve_index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/<path:path>")
def serve_static(path):
    # 优先返回实际文件，否则回退到 index.html（SPA 路由）
    file_path = os.path.join(STATIC_DIR, path)
    if os.path.isfile(file_path):
        return send_from_directory(STATIC_DIR, path)
    return send_from_directory(STATIC_DIR, "index.html")


# ---------------------------------------------------------------------------
# 启动
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    load_services()

    # 启动 WebSocket RPC 后台线程
    ws_thread = threading.Thread(target=run_ws_server, daemon=True)
    ws_thread.start()

    app.run(host="0.0.0.0", port=11021, debug=False)
