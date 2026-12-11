"""
Flask 主应用 - REST API + xuri-rpc-websocket 服务端。
使用 ExecutorManager 管理进程（pyte 终端缓存 + 轮转日志）。
"""
import asyncio
import json
import os
import uuid
import sys
import threading
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from process_manager import ExecutorManager, _find_pid_on_port

_BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = _BASE_DIR / "static"

# 将项目根目录加入 sys.path，以便导入 proj_info_exactor
_PROJECT_ROOT = _BASE_DIR.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))
from proj_info_exactor import extract_project_info

app = Flask(__name__)
CORS(app)

# 数据持久化文件
DATA_FILE = _BASE_DIR / "services.json"
PROJECTS_FILE = _BASE_DIR / "projects.json"
LOG_DIR = _BASE_DIR / "logs"

# 使用新的 ExecutorManager 管理进程
em = ExecutorManager(log_dir=LOG_DIR)

# 服务配置存储（内存 + JSON 持久化）
_services: dict = {}

# 项目配置存储（内存 + JSON 持久化）
_projects: dict = {}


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
    _services = {item["id"]: item for item in data}


def save_services():
    """将服务配置保存到 JSON 文件。"""
    data = list(_services.values())
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_projects():
    """从 JSON 文件加载项目配置。"""
    global _projects
    if not PROJECTS_FILE.exists():
        return
    with open(PROJECTS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    _projects = {item["id"]: item for item in data}


def save_projects():
    """将项目配置保存到 JSON 文件。"""
    data = list(_projects.values())
    with open(PROJECTS_FILE, "w", encoding="utf-8") as f:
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
    # ProcessExecutor 只看自己拉起的进程，不检测端口；
    # 端口被外部进程占用时会误报 idle，这里补充端口维度判断。
    status, pid = _side_status(executor, [cfg.get("port")])
    return {
        "id": service_id,
        "name": cfg["name"],
        "command": cfg["command"],
        "working_dir": cfg["working_dir"],
        "port": cfg.get("port"),
        "status": status,
        "pid": pid,
        "log_file": str(LOG_DIR / f"{service_id}.log"),
        "categories": cfg.get("categories", ""),
    }


# ---------------------------------------------------------------------------
# REST API
# ---------------------------------------------------------------------------

@app.route("/api/services", methods=["GET"])
def list_services():
    category = request.args.get("category")
    services = [_service_info(sid) for sid in _services]
    if category:
        services = [s for s in services if category in (s.get("categories") or "").split(",")]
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
        "categories": data.get("categories", ""),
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
    # 更新配置（只允许已知字段）
    for key in ("name", "command", "working_dir", "port", "categories"):
        if key in data:
            cfg[key] = data[key]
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
# 项目管理 REST API
# ---------------------------------------------------------------------------

def _side_status(executor, ports):
    """组合执行器状态与端口占用情况，得出该侧对外展示的 (status, pid)。

    ProcessExecutor 的状态只反映它自己拉起的进程是否存活，并不检测端口，
    因此外部命令（如手动 npm run dev / flask）占用端口时会误报为 idle。
    这里补充端口维度判断：
    - 本应用拉起且进程存活 (running/pending)：返回执行器状态与 pid
    - 否则端口正被监听：视为外部占用，返回 ('external', 端口 pid)
    - 否则：返回执行器状态 (finished) 或 ('idle', None)
    """
    if executor is not None and executor.status in ("running", "pending"):
        return executor.status, executor.pid
    for p in ports:
        try:
            port = int(p)
        except (TypeError, ValueError):
            continue
        pid = _find_pid_on_port(port)
        if pid:
            return "external", pid
    if executor is not None:
        return executor.status, executor.pid
    return "idle", None


def _project_info(project_id: str):
    """构建项目信息字典，合并配置与运行时状态。"""
    cfg = _projects.get(project_id)
    if not cfg:
        return None
    fe_id = f"{project_id}_fe"
    be_id = f"{project_id}_be"
    fe_executor = em.get_executor(fe_id)
    be_executor = em.get_executor(be_id)
    # 状态需同时参考端口占用：外部命令拉起的服务也应被识别为运行中
    fe_status, fe_pid = _side_status(fe_executor, [cfg.get("frontend_dev_port")])
    be_status, be_pid = _side_status(be_executor, [
        cfg.get("backend_dev_http_port"),
        cfg.get("backend_dev_ws_port"),
        cfg.get("backend_release_http_port"),
        cfg.get("backend_release_ws_port"),
    ])
    return {
        "id": project_id,
        "name": cfg["name"],
        "path": cfg["path"],
        "frontend_dev_port": cfg.get("frontend_dev_port"),
        "backend_dev_http_port": cfg.get("backend_dev_http_port"),
        "backend_dev_ws_port": cfg.get("backend_dev_ws_port"),
        "backend_release_http_port": cfg.get("backend_release_http_port"),
        "backend_release_ws_port": cfg.get("backend_release_ws_port"),
        "frontend_status": fe_status,
        "frontend_pid": fe_pid,
        "backend_status": be_status,
        "backend_pid": be_pid,
        "frontend_log": str(LOG_DIR / f"{fe_id}.log"),
        "backend_log": str(LOG_DIR / f"{be_id}.log"),
    }


@app.route("/api/projects", methods=["GET"])
def list_projects():
    projects = [_project_info(pid) for pid in _projects]
    return jsonify([p for p in projects if p])


@app.route("/api/projects", methods=["POST"])
def create_project():
    data = request.get_json()
    if not data or not data.get("name") or not data.get("path"):
        return jsonify({"error": "name 和 path 为必填项"}), 400
    project_path = Path(data["path"])
    if not project_path.is_dir():
        return jsonify({"error": f"项目目录不存在: {project_path}"}), 400
    # 尝试提取端口信息
    port_info = {}
    try:
        port_info = extract_project_info(project_path)
    except (FileNotFoundError, ValueError) as e:
        # 端口信息提取失败不影响创建，仅记录警告
        print(f"[警告] 提取项目端口信息失败: {e}")
    project_id = str(uuid.uuid4())[:8]
    _projects[project_id] = {
        "id": project_id,
        "name": data["name"],
        "path": str(project_path),
        **port_info,
    }
    save_projects()
    return jsonify(_project_info(project_id)), 201


@app.route("/api/projects/<project_id>", methods=["GET"])
def get_project(project_id):
    info = _project_info(project_id)
    if not info:
        return jsonify({"error": "项目不存在"}), 404
    return jsonify(info)


@app.route("/api/projects/<project_id>", methods=["PUT"])
def update_project(project_id):
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    data = request.get_json()
    # 停止并清理现有进程
    for suffix in ("_fe", "_be"):
        eid = f"{project_id}{suffix}"
        executor = em.get_executor(eid)
        if executor and executor.status in ("running", "pending"):
            em.stop_process(eid)
            em.remove_process(eid)
    if "name" in data:
        cfg["name"] = data["name"]
    if "path" in data:
        cfg["path"] = data["path"]
        # 重新提取端口信息
        try:
            port_info = extract_project_info(data["path"])
            cfg.update(port_info)
        except (FileNotFoundError, ValueError):
            pass
    save_projects()
    return jsonify(_project_info(project_id))


@app.route("/api/projects/<project_id>", methods=["DELETE"])
def delete_project(project_id):
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    for suffix in ("_fe", "_be"):
        eid = f"{project_id}{suffix}"
        executor = em.get_executor(eid)
        if executor:
            em.remove_process(eid)
    del _projects[project_id]
    save_projects()
    return jsonify({"ok": True})


@app.route("/api/projects/<project_id>/refresh-info", methods=["POST"])
def refresh_project_info(project_id):
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    try:
        port_info = extract_project_info(cfg["path"])
        cfg.update(port_info)
        save_projects()
    except (FileNotFoundError, ValueError) as e:
        return jsonify({"error": str(e)}), 400
    return jsonify(_project_info(project_id))


@app.route("/api/projects/<project_id>/frontend/start", methods=["POST"])
def start_project_frontend(project_id):
    """确保前端启动：已运行则跳过，未运行则拉起。"""
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    fe_id = f"{project_id}_fe"
    frontend_dir = Path(cfg["path"]) / "frontend"
    if not frontend_dir.is_dir():
        return jsonify({"error": f"前端目录不存在: {frontend_dir}"}), 400
    executor = em.get_executor(fe_id)
    if executor and executor.status in ("running", "pending"):
        return jsonify(_project_info(project_id))
    if executor:
        em.remove_process(fe_id)
    em.create_process(process_id=fe_id, command="npx vite", cwd=str(frontend_dir))
    em.start_process(fe_id)
    return jsonify(_project_info(project_id))


@app.route("/api/projects/<project_id>/frontend/stop", methods=["POST"])
def stop_project_frontend(project_id):
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    fe_id = f"{project_id}_fe"
    em.stop_process(fe_id, port=cfg.get("frontend_dev_port"))
    return jsonify(_project_info(project_id))


@app.route("/api/projects/<project_id>/backend/start", methods=["POST"])
def start_project_backend(project_id):
    """确保后端启动：已运行则跳过，未运行则拉起。"""
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    be_id = f"{project_id}_be"
    backend_dir = Path(cfg["path"]) / "backend"
    if not backend_dir.is_dir():
        return jsonify({"error": f"后端目录不存在: {backend_dir}"}), 400
    executor = em.get_executor(be_id)
    if executor and executor.status in ("running", "pending"):
        return jsonify(_project_info(project_id))
    if executor:
        em.remove_process(be_id)
    em.create_process(process_id=be_id, command="python main.py dev", cwd=str(backend_dir))
    em.start_process(be_id)
    return jsonify(_project_info(project_id))


@app.route("/api/projects/<project_id>/backend/stop", methods=["POST"])
def stop_project_backend(project_id):
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    be_id = f"{project_id}_be"
    em.stop_process(be_id, port=cfg.get("backend_dev_http_port"))
    return jsonify(_project_info(project_id))


@app.route("/api/projects/<project_id>/start-all", methods=["POST"])
def start_project_all(project_id):
    """一键确保启动：检查各进程状态，未运行的自动拉起。"""
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    # 确保前端启动
    fe_id = f"{project_id}_fe"
    frontend_dir = Path(cfg["path"]) / "frontend"
    if frontend_dir.is_dir():
        fe_executor = em.get_executor(fe_id)
        if not fe_executor or fe_executor.status not in ("running", "pending"):
            if fe_executor:
                em.remove_process(fe_id)
            em.create_process(process_id=fe_id, command="npx vite", cwd=str(frontend_dir))
            em.start_process(fe_id)
    # 确保后端启动
    be_id = f"{project_id}_be"
    backend_dir = Path(cfg["path"]) / "backend"
    if backend_dir.is_dir():
        be_executor = em.get_executor(be_id)
        if not be_executor or be_executor.status not in ("running", "pending"):
            if be_executor:
                em.remove_process(be_id)
            em.create_process(process_id=be_id, command="python main.py dev", cwd=str(backend_dir))
            em.start_process(be_id)
    return jsonify(_project_info(project_id))


@app.route("/api/projects/<project_id>/stop-all", methods=["POST"])
def stop_project_all(project_id):
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    fe_id = f"{project_id}_fe"
    be_id = f"{project_id}_be"
    em.stop_process(fe_id, port=cfg.get("frontend_dev_port"))
    em.stop_process(be_id, port=cfg.get("backend_dev_http_port"))
    return jsonify(_project_info(project_id))


@app.route("/api/projects/<project_id>/frontend/logs", methods=["GET"])
def get_project_frontend_logs(project_id):
    fe_id = f"{project_id}_fe"
    try:
        content = em.dump_terminal(fe_id)
    except KeyError:
        content = ""
    return jsonify({"logs": content})


@app.route("/api/projects/<project_id>/backend/logs", methods=["GET"])
def get_project_backend_logs(project_id):
    be_id = f"{project_id}_be"
    try:
        content = em.dump_terminal(be_id)
    except KeyError:
        content = ""
    return jsonify({"logs": content})


@app.route("/api/projects/<project_id>/open-dir", methods=["POST"])
def open_project_dir(project_id):
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    project_path = cfg.get("path", "")
    if not project_path or not Path(project_path).is_dir():
        return jsonify({"error": "项目目录不存在"}), 400
    os.startfile(project_path)
    return jsonify({"ok": True})


@app.route("/api/projects/<project_id>/open-page", methods=["POST"])
def open_project_page(project_id):
    """在浏览器中打开项目前端页面。"""
    import webbrowser
    cfg = _projects.get(project_id)
    if not cfg:
        return jsonify({"error": "项目不存在"}), 404
    port = cfg.get("frontend_dev_port")
    if not port:
        return jsonify({"error": "未找到前端端口信息"}), 400
    url = f"http://localhost:{port}"
    webbrowser.open(url)
    return jsonify({"ok": True, "url": url})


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
    load_projects()

    # 启动 WebSocket RPC 后台线程
    ws_thread = threading.Thread(target=run_ws_server, daemon=True)
    ws_thread.start()

    app.run(host="0.0.0.0", port=11021, debug=False)
