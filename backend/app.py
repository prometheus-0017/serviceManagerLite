"""
Flask 主应用 - REST API + xuri-rpc-websocket 服务端。
使用 ExecutorManager 管理进程（pyte 终端缓存 + 轮转日志）。
"""
import asyncio
import json
import os
import uuid
import threading
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from process_manager import ExecutorManager

_BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = _BASE_DIR / "static"

app = Flask(__name__)
CORS(app)

# 数据持久化文件
DATA_FILE = _BASE_DIR / "services.json"
LOG_DIR = _BASE_DIR / "logs"

# 使用新的 ExecutorManager 管理进程
em = ExecutorManager(log_dir=LOG_DIR)

# 服务配置存储（内存 + JSON 持久化）
_services: dict = {}


# ---------------------------------------------------------------------------
# 状态映射
# ---------------------------------------------------------------------------

def _map_status(executor_status: str) -> str:
    """将 ExecutorManager 的状态映射为前端期望的状态。"""
    if executor_status in ("running", "pending"):
        return "running"
    return "stopped"


# ---------------------------------------------------------------------------
# 持久化
# ---------------------------------------------------------------------------

def load_services():
    """从 JSON 文件加载服务配置。"""
    global _services
    if not DATA_FILE.exists():
        return
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    for svc_data in data:
        svc_id = svc_data["id"]
        # 归一化：name 强制为字符串，categories 强制为逗号分隔字符串
        raw_name = svc_data["name"]
        name = str(raw_name[0]) if isinstance(raw_name, list) else str(raw_name)
        raw_cats = svc_data.get("categories", "")
        cats = ", ".join(str(c) for c in raw_cats) if isinstance(raw_cats, list) else str(raw_cats)
        _services[svc_id] = {
            "id": svc_id,
            "name": name,
            "command": svc_data["command"],
            "working_dir": svc_data.get("working_dir", ""),
            "port": svc_data.get("port"),
            "categories": cats,
        }


def save_services():
    """将服务配置保存到 JSON 文件。"""
    data = list(_services.values())
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------

def _service_info(service_id: str):
    """构建服务信息字典，合并配置与运行时状态。"""
    cfg = _services.get(service_id)
    if not cfg:
        return None
    executor = em.get_executor(service_id)
    info = executor.get_info() if executor else {"status": "idle", "pid": None}
    return {
        "id": service_id,
        "name": cfg["name"],
        "command": cfg["command"],
        "working_dir": cfg["working_dir"],
        "port": cfg.get("port"),
        "status": _map_status(info.get("status", "idle")),
        "pid": info.get("pid"),
        "log_file": str(LOG_DIR / f"{service_id}.log"),
        "categories": list(cfg.get("categories", [])),
    }


# ---------------------------------------------------------------------------
# REST API
# ---------------------------------------------------------------------------

@app.route("/api/services", methods=["GET"])
def list_services():
    category = request.args.get("category")
    services = [_service_info(sid) for sid in _services]
    if category:
        services = [s for s in services if category in s.get("categories", [])]
    return jsonify(services)


@app.route("/api/services", methods=["POST"])
def create_service():
    data = request.get_json()
    if not data or not data.get("name") or not data.get("command"):
        return jsonify({"error": "name 和 command 为必填项"}), 400
    service_id = str(uuid.uuid4())[:8]
    _services[service_id] = {
        "id": service_id,
        "name": data["name"],
        "command": data["command"],
        "working_dir": data.get("working_dir", ""),
        "port": data.get("port"),
        "categories": data.get("categories", ''),
    }
    save_services()
    return jsonify(_service_info(service_id)), 201


@app.route("/api/services/<service_id>", methods=["GET"])
def get_service(service_id):
    info = _service_info(service_id)
    if not info:
        return jsonify({"error": "服务不存在"}), 404
    return jsonify(info)


@app.route("/api/services/<service_id>", methods=["PUT"])
def update_service(service_id):
    cfg = _services.get(service_id)
    if not cfg:
        return jsonify({"error": "服务不存在"}), 404
    data = request.get_json()
    # 如果进程正在运行，先停止（清理旧的 executor 资源）
    executor = em.get_executor(service_id)
    if executor and executor.status == "running":
        em.stop_process(service_id, port=cfg.get("port"))
        em.remove_process(service_id, port=cfg.get("port"))
    # 更新配置
    if "name" in data:
        cfg["name"] = str(data["name"]) if not isinstance(data["name"], list) else str(data["name"][0]) if data["name"] else ""
    if "command" in data:
        cfg["command"] = data["command"]
    if "working_dir" in data:
        cfg["working_dir"] = data["working_dir"]
    if "port" in data:
        cfg["port"] = data["port"]
    if "categories" in data:
        cat = data["categories"]
        cfg["categories"] = cat if isinstance(cat, str) else ", ".join(str(c) for c in cat) if isinstance(cat, list) else str(cat)
    save_services()
    return jsonify(_service_info(service_id))


@app.route("/api/services/<service_id>", methods=["DELETE"])
def delete_service(service_id):
    cfg = _services.get(service_id)
    if not cfg:
        return jsonify({"error": "服务不存在"}), 404
    # 停止并移除进程（完整清理）
    em.remove_process(service_id, port=cfg.get("port"))
    del _services[service_id]
    save_services()
    return jsonify({"ok": True})


@app.route("/api/services/<service_id>/start", methods=["POST"])
def start_service(service_id):
    cfg = _services.get(service_id)
    if not cfg:
        return jsonify({"error": "服务不存在"}), 404
    # 如果已有运行中的进程，先清理
    executor = em.get_executor(service_id)
    if executor and executor.status in ("running", "pending"):
        em.stop_process(service_id, port=cfg.get("port"))
        em.remove_process(service_id, port=cfg.get("port"))
    # 创建并启动新进程
    em.create_process(
        process_id=service_id,
        command=cfg["command"],
        cwd=cfg["working_dir"] or None,
    )
    em.start_process(service_id)
    return jsonify(_service_info(service_id))


@app.route("/api/services/<service_id>/stop", methods=["POST"])
def stop_service(service_id):
    cfg = _services.get(service_id)
    if not cfg:
        return jsonify({"error": "服务不存在"}), 404
    # 终止进程（保留 executor 以便查看日志）
    em.stop_process(service_id, port=cfg.get("port"))
    return jsonify(_service_info(service_id))


@app.route("/api/services/<service_id>/restart", methods=["POST"])
def restart_service(service_id):
    cfg = _services.get(service_id)
    if not cfg:
        return jsonify({"error": "服务不存在"}), 404
    # 清理旧进程
    em.remove_process(service_id, port=cfg.get("port"))
    # 创建并启动新进程
    em.create_process(
        process_id=service_id,
        command=cfg["command"],
        cwd=cfg["working_dir"] or None,
    )
    em.start_process(service_id)
    return jsonify(_service_info(service_id))


@app.route("/api/services/restart-stopped", methods=["POST"])
def restart_stopped_services():
    results = []
    for sid, cfg in _services.items():
        executor = em.get_executor(sid)
        if not executor or executor.status not in ("running", "pending"):
            em.remove_process(sid, port=cfg.get("port"))
            em.create_process(
                process_id=sid,
                command=cfg["command"],
                cwd=cfg["working_dir"] or None,
            )
            em.start_process(sid)
            results.append(_service_info(sid))
    return jsonify({"restarted": len(results), "services": results})


@app.route("/api/services/restart-all", methods=["POST"])
def restart_all_services():
    results = []
    for sid, cfg in _services.items():
        em.remove_process(sid, port=cfg.get("port"))
        em.create_process(
            process_id=sid,
            command=cfg["command"],
            cwd=cfg["working_dir"] or None,
        )
        em.start_process(sid)
        results.append(_service_info(sid))
    return jsonify({"restarted": len(results), "services": results})


@app.route("/api/services/restart-batch", methods=["POST"])
def restart_batch():
    data = request.get_json() or {}
    ids = data.get("ids", [])
    results = []
    for sid in ids:
        cfg = _services.get(sid)
        if cfg:
            em.remove_process(sid, port=cfg.get("port"))
            em.create_process(
                process_id=sid,
                command=cfg["command"],
                cwd=cfg["working_dir"] or None,
            )
            em.start_process(sid)
            results.append(_service_info(sid))
    return jsonify({"restarted": len(results), "services": results})


@app.route("/api/services/start-batch", methods=["POST"])
def start_batch():
    data = request.get_json() or {}
    ids = data.get("ids", [])
    results = []
    for sid in ids:
        cfg = _services.get(sid)
        if cfg:
            executor = em.get_executor(sid)
            if not executor or executor.status not in ("running", "pending"):
                em.remove_process(sid, port=cfg.get("port"))
                em.create_process(
                    process_id=sid,
                    command=cfg["command"],
                    cwd=cfg["working_dir"] or None,
                )
                em.start_process(sid)
            results.append(_service_info(sid))
    return jsonify({"started": len(results), "services": results})


@app.route("/api/services/<service_id>/open-dir", methods=["POST"])
def open_working_dir(service_id):
    cfg = _services.get(service_id)
    if not cfg:
        return jsonify({"error": "服务不存在"}), 404
    working_dir = cfg.get("working_dir", "")
    if not working_dir or not Path(working_dir).is_dir():
        return jsonify({"error": "工作目录不存在"}), 400
    os.startfile(working_dir)
    return jsonify({"ok": True})


@app.route("/api/services/<service_id>/logs", methods=["GET"])
def get_logs(service_id):
    if service_id not in _services:
        return jsonify({"error": "服务不存在"}), 404
    try:
        content = em.dump_terminal(service_id)
    except KeyError:
        content = ""
    return jsonify({"logs": content})


# ---------------------------------------------------------------------------
# xuri-rpc-websocket 服务端（后台线程）
# ---------------------------------------------------------------------------

class ServiceRPCObject:
    """暴露给被管理服务的 RPC 对象。"""

    def ping(self):
        return "pong"

    def report_status(self, service_id, status):
        cfg = _services.get(service_id)
        if cfg:
            cfg["status"] = status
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
    file_path = Path(STATIC_DIR) / path
    if file_path.is_file():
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
