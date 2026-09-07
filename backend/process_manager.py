"""
子进程管理器 - 管理本地服务的启动、停止、重启和输出捕获。
"""
import subprocess
import threading
import uuid
import os
import time
import re
import socket
import queue
import codecs
from collections import deque
from typing import Optional, Dict, Any, Callable, List


# ===========================================================================
# Windows 注册表环境变量读取与展开
# ===========================================================================

def _read_registry_env() -> Dict[str, str]:
    """从 Windows 注册表读取系统级和用户级环境变量（原始值，未展开）。"""
    if os.name != "nt":
        return {}
    try:
        import winreg
    except ImportError:
        return {}

    raw_vars: Dict[str, str] = {}

    # 注册表路径: (根键, 子键路径)
    reg_paths = [
        (winreg.HKEY_LOCAL_MACHINE,
         r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        (winreg.HKEY_CURRENT_USER, r"Environment"),
    ]

    for root_key, sub_key in reg_paths:
        try:
            with winreg.OpenKey(root_key, sub_key) as key:
                i = 0
                while True:
                    try:
                        name, value, vtype = winreg.EnumValue(key, i)
                        raw_vars[name.upper()] = value
                        i += 1
                    except OSError:
                        break
        except OSError:
            pass

    return raw_vars


def _expand_env_vars(raw_vars: Dict[str, str]) -> Dict[str, str]:
    """展开环境变量中的 %VAR% 引用，不修改 os.environ。"""
    # 合并 os.environ 作为兜底查找源（只读，不修改）
    lookup: Dict[str, str] = dict(os.environ)
    lookup.update(raw_vars)
    pattern = re.compile(r"%([^%]+)%")
    resolved: Dict[str, str] = {}

    def _resolve(name: str, visiting: set) -> str:
        upper = name.upper()
        if upper in resolved:
            return resolved[upper]
        if upper in visiting:
            return ""  # 循环引用
        raw = lookup.get(upper, "")
        visiting.add(upper)
        result = pattern.sub(lambda m: _resolve(m.group(1), visiting), raw)
        visiting.discard(upper)
        resolved[upper] = result
        return result

    for key in raw_vars:
        _resolve(key, set())

    return {k: resolved.get(k.upper(), v) for k, v in raw_vars.items()}


def _build_full_env() -> Dict[str, str]:
    """构建完整的环境变量字典：当前进程环境 + 注册表展开后的变量覆盖。"""
    env = dict(os.environ)
    if os.name == "nt":
        raw = _read_registry_env()
        if raw:
            expanded = _expand_env_vars(raw)
            env.update(expanded)
    return env


def _find_pid_on_port(port: int) -> Optional[int]:
    """查找占用指定端口的进程 PID（Windows）。"""
    try:
        result = subprocess.run(
            ['netstat', '-ano'],
            capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.splitlines():
            match = re.search(r':(\d+)\s+\S+\s+LISTENING\s+(\d+)', line)
            if match and int(match.group(1)) == port:
                pid = int(match.group(2))
                if pid != 0:
                    return pid
    except Exception:
        pass
    return None


class ServiceProcess:
    """管理单个服务进程。"""

    def __init__(self, service_id: str, name: str, command: str,
                 working_dir: str, log_dir: str, port: Optional[int] = None,
                 categories: Optional[list] = None):
        self.service_id = service_id
        self.name = name
        self.command = command
        self.working_dir = working_dir
        self.port = port
        self.categories: list = categories or []
        self.process: Optional[subprocess.Popen] = None
        self.status = "stopped"  # running / stopped / error
        self.pid: Optional[int] = None
        self.log_file: str = os.path.join(log_dir, f"{service_id}.log")
        # 内存缓冲区，保留最近 5000 行供前端查看
        self.log_buffer: deque = deque(maxlen=5000)
        self._lock = threading.Lock()
        self._reader_thread: Optional[threading.Thread] = None
        self._log_fh = None
        self._intended_running = False  # 标记是否由我们主动启动

    def _check_port_status(self) -> str:
        """检查端口状态，返回 'running'/'external'/'stopped'。"""
        if not self.port:
            return self.status
        
        pid_on_port = _find_pid_on_port(self.port)
        
        if pid_on_port is None:
            return "stopped"
        
        # 端口被占用：如果我们主动启动了它，就认为是我们的服务在运行
        # （Windows shell=True 时 Popen PID 可能不等于实际监听端口的子进程 PID）
        if self._intended_running:
            return "running"
        
        # 不是我们启动的，视为外部占用
        return "external"

    def _kill_external(self, port_pid: int):
        """杀死占用端口的外部进程。"""
        try:
            subprocess.run(
                ['taskkill', '/F', '/PID', str(port_pid)],
                capture_output=True, timeout=5
            )
            self._append_log(f"[INFO] 已杀死外部进程 PID={port_pid}\n")
        except Exception as e:
            self._append_log(f"[ERROR] 杀死外部进程失败: {e}\n")

    def start(self) -> Dict[str, Any]:
        """启动服务进程。"""
        if self.status == "running" and self.process and self.process.poll() is None:
            return self.to_dict()

        os.makedirs(os.path.dirname(self.log_file), exist_ok=True)
        self._log_fh = open(self.log_file, "a", encoding="utf-8")

        try:
            child_env = _build_full_env()
            self.process = subprocess.Popen(
                self.command,
                shell=True,
                cwd=self.working_dir or None,
                env=child_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=1,
                universal_newlines=True,
            )
            self.pid = self.process.pid
            self.status = "running"
            self._intended_running = True

            # 启动输出读取线程
            self._reader_thread = threading.Thread(
                target=self._read_output, daemon=True
            )
            self._reader_thread.start()
        except Exception as e:
            self.status = "error"
            self._append_log(f"[ERROR] 启动失败: {e}\n")
            if self._log_fh:
                self._log_fh.close()
                self._log_fh = None

        return self.to_dict()

    def stop(self, timeout: float = 5.0) -> Dict[str, Any]:
        """停止服务进程。"""
        self._intended_running = False

        # 如果有端口配置，检查并杀死外部进程
        if self.port:
            port_pid = _find_pid_on_port(self.port)
            if port_pid:
                self._kill_external(port_pid)
                time.sleep(0.3)
        
        if self.process is None or self.process.poll() is not None:
            self.status = "stopped"
            self.pid = None
            return self.to_dict()

        try:
            self.process.terminate()
            try:
                self.process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)
        except Exception as e:
            self._append_log(f"[ERROR] 停止进程异常: {e}\n")
        finally:
            # 等待 reader 线程排空剩余输出后再关闭日志
            if self._reader_thread and self._reader_thread.is_alive():
                self._reader_thread.join(timeout=2)
            self.status = "stopped"
            self.pid = None
            self._close_log()

        return self.to_dict()

    def restart(self) -> Dict[str, Any]:
        """重启服务进程。"""
        self._intended_running = False

        # 如果有端口配置，先检查并杀死外部进程
        if self.port:
            port_pid = _find_pid_on_port(self.port)
            if port_pid:
                self._kill_external(port_pid)
                time.sleep(0.5)
        
        self.stop()
        time.sleep(0.5)
        return self.start()

    def check_status(self) -> str:
        """检查并更新进程状态。

        注意：error 状态一旦设置便持久保留，直到用户主动重启，
        避免被后续的端口/进程检查覆盖掉。
        """
        # error 状态保持不变，直到用户主动操作（重启/停止）
        if self.status == "error":
            return self.status

        if self.port:
            port_status = self._check_port_status()
            if port_status == "external":
                self.status = "external"
                return self.status
            elif port_status == "running":
                self.status = "running"
                return self.status
            elif port_status == "stopped":
                # 如果我们主动启动了但端口还没绑定，保持 running 状态
                if self._intended_running:
                    return self.status
                if self.status == "running":
                    self.status = "stopped"
                    self._append_log(f"[INFO] 进程已退出\n")
                    self._close_log()
                self.status = "stopped"
                self.pid = None
                self._intended_running = False
                return self.status
        
        # 没有配置端口时，使用原有逻辑
        if self.process is not None:
            ret = self.process.poll()
            if ret is not None:
                if self.status == "running":
                    self.status = "stopped"
                    self._append_log(f"[INFO] 进程已退出, 返回码: {ret}\n")
                    self._close_log()
                self.pid = None
        return self.status

    def get_logs(self, lines: int = 200) -> str:
        """获取最近的日志输出。"""
        with self._lock:
            items = list(self.log_buffer)
        return "".join(items[-lines:])

    def to_dict(self) -> Dict[str, Any]:
        self.check_status()
        return {
            "id": self.service_id,
            "name": self.name,
            "command": self.command,
            "working_dir": self.working_dir,
            "port": self.port,
            "status": self.status,
            "pid": self.pid,
            "log_file": self.log_file,
            "categories": list(self.categories),
        }

    def _read_output(self):
        """从进程 stdout 分块读取输出并写入日志文件和缓冲区。

        使用 read() 而非 readline()，避免进程输出不以换行结尾时
        readline() 阻塞等待导致最后一段日志无法输出。
        """
        try:
            while True:
                chunk = self.process.stdout.read(1)
                if not chunk:
                    break
                self._append_log(chunk)
        except Exception:
            pass
        finally:
            # 进程结束
            if self.process.poll() is not None:
                self.check_status()

    def _append_log(self, text: str):
        with self._lock:
            self.log_buffer.append(text)
            if self._log_fh and not self._log_fh.closed:
                try:
                    self._log_fh.write(text)
                    self._log_fh.flush()
                except Exception:
                    pass

    def _close_log(self):
        if self._log_fh and not self._log_fh.closed:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None


class ProcessManager:
    """管理所有服务进程的容器。"""

    def __init__(self, log_dir: str = "logs"):
        self.services: Dict[str, ServiceProcess] = {}
        self.log_dir = os.path.abspath(log_dir)
        os.makedirs(self.log_dir, exist_ok=True)

    def create_service(self, name: str, command: str,
                       working_dir: str = "", port: Optional[int] = None,
                       categories: Optional[list] = None) -> Dict[str, Any]:
        service_id = str(uuid.uuid4())[:8]
        svc = ServiceProcess(
            service_id=service_id,
            name=name,
            command=command,
            working_dir=working_dir,
            log_dir=self.log_dir,
            port=port,
            categories=categories,
        )
        self.services[service_id] = svc
        return svc.to_dict()

    def get_service(self, service_id: str) -> Optional[ServiceProcess]:
        return self.services.get(service_id)

    def get_all_services(self):
        return [svc.to_dict() for svc in self.services.values()]

    def update_service(self, service_id: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        svc = self.services.get(service_id)
        if not svc:
            return None
        if "name" in data:
            svc.name = data["name"]
        if "command" in data:
            svc.command = data["command"]
        if "working_dir" in data:
            svc.working_dir = data["working_dir"]
        if "port" in data:
            svc.port = data["port"]
        if "categories" in data:
            svc.categories = list(data["categories"])
        return svc.to_dict()

    def delete_service(self, service_id: str) -> bool:
        svc = self.services.get(service_id)
        if not svc:
            return False
        if svc.status == "running":
            svc.stop()
        del self.services[service_id]
        return True

    def start_service(self, service_id: str) -> Optional[Dict[str, Any]]:
        svc = self.services.get(service_id)
        if not svc:
            return None
        return svc.start()

    def stop_service(self, service_id: str) -> Optional[Dict[str, Any]]:
        svc = self.services.get(service_id)
        if not svc:
            return None
        return svc.stop()

    def restart_service(self, service_id: str) -> Optional[Dict[str, Any]]:
        svc = self.services.get(service_id)
        if not svc:
            return None
        return svc.restart()

    def restart_stopped_services(self) -> list:
        """重启所有未运行的服务（stopped / error 状态）。"""
        results = []
        for svc in self.services.values():
            svc.check_status()
            if svc.status != "running":
                results.append(svc.start())
        return results

    def restart_all_services(self) -> list:
        """重启所有服务。"""
        results = []
        for svc in self.services.values():
            results.append(svc.restart())
        return results

    def restart_by_ids(self, ids: list) -> list:
        """按指定 ID 列表批量重启服务。"""
        results = []
        for sid in ids:
            svc = self.services.get(sid)
            if svc:
                results.append(svc.restart())
        return results

    def start_by_ids(self, ids: list) -> list:
        """按指定 ID 列表批量启动未运行的服务。"""
        results = []
        for sid in ids:
            svc = self.services.get(sid)
            if svc:
                svc.check_status()
                if svc.status != "running":
                    results.append(svc.start())
        return results

    def get_logs(self, service_id: str, lines: int = 200) -> Optional[str]:
        svc = self.services.get(service_id)
        if not svc:
            return None
        return svc.get_logs(lines)


# ===========================================================================
# 新架构: 进程执行框架
# ===========================================================================


class ProcessExecutor:
    """
    进程执行机构。

    接受常见进程启动参数，管理进程生命周期。

    状态流转: idle -> pending -> running -> finished
    - idle:     初始状态 / 尚未启动
    - pending:  已提交启动请求，进程正在创建中
    - running:  进程正在运行
    - finished: 进程已退出

    Attributes:
        status:    当前状态 (idle/pending/running/finished)
        exit_code: 退出码，进程未结束时为 None
        pid:       进程 PID，未启动时返回 None
    """

    def __init__(
        self,
        command,
        cwd: str = None,
        env: dict = None,
        shell: bool = True,
        encoding: str = "utf-8",
        errors: str = "replace",
        output_callback: Callable[[str], None] = None,
        error_callback: Callable[[str], None] = None,
    ):
        """
        Args:
            command:          命令，str(shell=True) 或 list(shell=False)
            cwd:              工作目录
            env:              环境变量，None 时继承当前环境
            shell:            是否通过 shell 执行
            encoding:         输出编码
            errors:           编码错误处理策略
            output_callback:  stdout 输出回调  callback(text: str)
            error_callback:   stderr 输出回调  callback(text: str)
        """
        if isinstance(command, str):
            self._args = command
        else:
            self._args = list(command)
        self._cwd = cwd
        self._env = env
        self._shell = shell
        self._encoding = encoding
        self._errors = errors
        self._output_callback = output_callback
        self._error_callback = error_callback

        self._status: str = "idle"
        self._exit_code: Optional[int] = None
        self._process: Optional[subprocess.Popen] = None
        self._pid: Optional[int] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._stdout_thread: Optional[threading.Thread] = None
        self._stderr_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    # ---- 状态属性 ----

    @property
    def status(self) -> str:
        return self._status

    @property
    def exit_code(self) -> Optional[int]:
        return self._exit_code

    @property
    def pid(self) -> Optional[int]:
        return self._pid

    # ---- 生命周期 ----

    def start(self):
        """启动进程。仅 idle / finished 状态可调用。"""
        if self._status not in ("idle", "finished"):
            raise RuntimeError(f"Cannot start: status={self._status}")
        self._exit_code = None
        self._process = None
        self._pid = None
        self._stdout_thread = None
        self._stderr_thread = None
        self._status = "pending"
        self._worker_thread = threading.Thread(target=self._run, daemon=True)
        self._worker_thread.start()

    def _run(self):
        """工作线程：创建进程、启动读取线程、等待退出。"""
        try:
            self._status = "running"
            creationflags = 0
            if os.name == "nt":
                creationflags = subprocess.CREATE_NO_WINDOW
            self._process = subprocess.Popen(
                self._args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=self._cwd,
                env=self._env,
                shell=self._shell,
                creationflags=creationflags,
            )
            self._pid = self._process.pid

            self._stdout_thread = threading.Thread(
                target=self._read_stream,
                args=("output", self._process.stdout),
                daemon=True,
            )
            self._stderr_thread = threading.Thread(
                target=self._read_stream,
                args=("error", self._process.stderr),
                daemon=True,
            )
            self._stdout_thread.start()
            self._stderr_thread.start()

            self._process.wait()
            self._exit_code = self._process.returncode
        except Exception as e:
            self._exit_code = -1
            if self._error_callback:
                try:
                    self._error_callback(f"[ProcessExecutor] 启动失败: {e}\n")
                except Exception:
                    pass
        finally:
            if self._stdout_thread:
                self._stdout_thread.join(timeout=3)
            if self._stderr_thread:
                self._stderr_thread.join(timeout=3)
            self._status = "finished"
            self._process = None

    def _read_stream(self, stream_type: str, stream):
        """逐字节读取二进制流，用增量解码器解码后分发到对应回调。

        - 二进制模式：避免 universal_newlines 翻译 \r\n，保留原始 \r
        - read(1)：每次只阻塞等 1 字节，保证实时性
        - incrementaldecoder：内部缓冲，正确处理跨字节的多字节 UTF-8
        - 将裸 \\n 补为 \\r\\n，模拟真实终端行为，确保 pyte 正确渲染
        """
        callback = (
            self._output_callback if stream_type == "output"
            else self._error_callback
        )
        decoder = codecs.getincrementaldecoder(self._encoding)(
            errors=self._errors
        )
        prev_was_cr = False  # 跟踪前一个字节是否为 \r
        try:
            while True:
                raw = stream.read(1)
                if not raw:
                    break
                text = decoder.decode(raw, False)
                if text and callback:
                    try:
                        # 裸 \n 补 \r：pyte 需要 \r\n 才能正确换行
                        if text == "\n" and not prev_was_cr:
                            callback("\r\n")
                        else:
                            callback(text)
                        prev_was_cr = (raw == b"\r")
                        print(text, end="")
                    except Exception:
                        pass
        except Exception:
            pass

    # ---- 交互 ----

    def write(self, data: str):
        """向进程 stdin 写入数据。

        将 \\n 翻译为 \\r\\n，模拟真实终端行为。
        因为 stdin 是二进制 pipe，不会自动做行尾翻译。
        """
        if self._process and self._process.stdin and self._status == "running":
            try:
                # 真实终端会将 LF 转为 CRLF，这里模拟该行为
                # 先统一为 LF，再转为 CRLF，避免 \r\n 变成 \r\r\n
                data = data.replace("\r\n", "\n").replace("\r", "\n")
                data = data.replace("\n", "\r\n")
                raw = data.encode(self._encoding, errors=self._errors)
                self._process.stdin.write(raw)
                self._process.stdin.flush()
            except (BrokenPipeError, OSError):
                pass

    def terminate(self):
        """发送 terminate 信号。"""
        if self._process and self._status == "running":
            self._process.terminate()

    def kill(self):
        """强制杀死进程。"""
        if self._process and self._status == "running":
            self._process.kill()

    def get_info(self) -> Dict[str, Any]:
        """返回进程快照信息。"""
        cmd = self._args if isinstance(self._args, str) else " ".join(self._args)
        return {
            "pid": self._pid,
            "status": self._status,
            "exit_code": self._exit_code,
            "command": cmd,
        }


class MessageHandler:
    """
    消息处理机构。

    带一个内部队列缓冲来自进程执行机构的 output / error，
    后台工作线程将消息分发给所有已注册的 callback。

    用法::

        handler = MessageHandler()
        handler.add_callback(pyte_cache.process)
        handler.add_callback(rotating_log.process)
        # 作为 callback 传给 ProcessExecutor:
        executor = ProcessExecutor(cmd, output_callback=handler.feed,
                                   error_callback=handler.feed)
    """

    def __init__(self, max_queue_size: int = 10000):
        self._queue: queue.Queue = queue.Queue(maxsize=max_queue_size)
        self._callbacks: List[Callable[[str], None]] = []
        self._running = True
        self._lock = threading.Lock()
        # 用 pending 计数器 + Condition 保证 drain() 的可靠性
        # queue.empty() 不可靠：worker 已 get 但尚未处理完时 empty() 为 True
        self._pending = 0
        self._drain_cond = threading.Condition()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    def feed(self, text: str):
        """入队一条消息（线程安全，非阻塞）。"""
        if self._running:
            try:
                with self._drain_cond:
                    self._pending += 1
                self._queue.put_nowait(text)
            except queue.Full:
                with self._drain_cond:
                    self._pending -= 1
                    if self._pending == 0:
                        self._drain_cond.notify_all()

    def add_callback(self, callback: Callable[[str], None]):
        """注册一个消息处理回调。"""
        with self._lock:
            self._callbacks.append(callback)

    def remove_callback(self, callback: Callable[[str], None]):
        """移除一个消息处理回调。"""
        with self._lock:
            try:
                self._callbacks.remove(callback)
            except ValueError:
                pass

    def drain(self):
        """阻塞等待队列中所有待处理消息被消费完毕（包括回调执行完成）。"""
        with self._drain_cond:
            while self._pending > 0:
                self._drain_cond.wait(timeout=0.1)

    def stop(self):
        """停止工作线程。"""
        self._running = False
        self._worker.join(timeout=2)

    def _worker_loop(self):
        while self._running or not self._queue.empty():
            try:
                item = self._queue.get(timeout=0.05)
                with self._lock:
                    cbs = list(self._callbacks)
                for cb in cbs:
                    try:
                        cb(item)
                    except Exception:
                        pass
                self._queue.task_done()
                with self._drain_cond:
                    self._pending -= 1
                    if self._pending == 0:
                        self._drain_cond.notify_all()
            except queue.Empty:
                continue


# ANSI 颜色码常量（供 char_to_ansi_sequences 使用）
ANSI_FG = {
    'black': 30, 'red': 31, 'green': 32, 'yellow': 33,
    'blue': 34, 'magenta': 35, 'cyan': 36, 'white': 37,
}
ANSI_BG = {
    'black': 40, 'red': 41, 'green': 42, 'yellow': 43,
    'blue': 44, 'magenta': 45, 'cyan': 46, 'white': 47,
}
BRIGHT_FG = {
    'black': 90, 'red': 91, 'green': 92, 'yellow': 93,
    'blue': 94, 'magenta': 95, 'cyan': 96, 'white': 97,
}
BRIGHT_BG = {
    'black': 100, 'red': 101, 'green': 102, 'yellow': 103,
    'blue': 104, 'magenta': 105, 'cyan': 106, 'white': 107,
}

def screen_buffer_to_ansi_with_attributes(buffer, width=80, height=24):
    """
    将带有属性的屏幕缓冲区转换为完整的 ANSI 序列字符串。
    """
    sequences = []
    # 清屏并重置
    sequences.append('\033[2J\033[H\033[0m')

    prev_fg, prev_bg, prev_attrs = None, None, None

    for row in range(height):
        if row in buffer:
            # 移动光标到该行开始
            sequences.append(f'\033[{row + 1};1H')
            line_parts = []
            for col in range(width):
                char_obj = buffer[row].get(col)
                ansi_part, prev_fg, prev_bg, prev_attrs = char_to_ansi_sequences(
                    char_obj, prev_fg, prev_bg, prev_attrs
                )
                line_parts.append(ansi_part)
            # 合并该行
            line_str = ''.join(line_parts)
            # 移除行尾可能的空格（但保留样式重置的影响）
            # 注意：rstrip() 可能会移除重要的空格，这里为了模拟终端，我们保留或在行尾重置
            # 通常在行尾重置样式更安全
            line_str += "\033[0m" # 行尾重置，避免影响下一行
            sequences.append(line_str)
        # else: 该行为空，光标位置已由 \033[H 和行移动控制

    return ''.join(sequences)
def char_to_ansi_sequences(char_obj, previous_fg=None, previous_bg=None, previous_attrs=None):
    """
    将单个 pyte Char 对象转换为带 ANSI 转义序列的字符串。
    通过跟踪前一个字符的样式状态，只在样式变化时发送控制序列。

    :param char_obj: pyte Char 对象（或 None 表示空位）。
    :param previous_fg: 前一个字符的前景色。
    :param previous_bg: 前一个字符的背景色。
    :param previous_attrs: 前一个字符的属性集合 (set)。
    :return: (ansi_sequence, current_fg, current_bg, current_attrs)
    """
    try:
        from pyte.graphics import Default
    except ImportError:
        Default = type(None)  # fallback

    if char_obj is None:
        return ' ', previous_fg, previous_bg, previous_attrs or set()

    codes = []
    current_attrs = set()

    # ---- 文本属性 ----
    if char_obj.bold:
        codes.append('1');       current_attrs.add('bold')
    if char_obj.italics:
        codes.append('3');       current_attrs.add('italics')
    if char_obj.underscore:
        codes.append('4');       current_attrs.add('underscore')
    if char_obj.blink:
        codes.append('5');       current_attrs.add('blink')
    if char_obj.reverse:
        codes.append('7');       current_attrs.add('reverse')
    if char_obj.strikethrough:
        codes.append('9');       current_attrs.add('strikethrough')

    # ---- 前景色 ----
    fg = char_obj.fg
    if isinstance(fg, Default):
        pass  # 默认色，不添加代码
    elif isinstance(fg, str):
        if fg.startswith('bright_'):
            base = fg[7:]
            if base in BRIGHT_FG:
                codes.append(str(BRIGHT_FG[base]))
                current_attrs.add(f'fg:{base}')
        elif fg in ANSI_FG:
            codes.append(str(ANSI_FG[fg]))
            current_attrs.add(f'fg:{fg}')
    elif isinstance(fg, tuple):
        # 256 色: (256, n)  RGB: (r, g, b)
        if len(fg) == 2 and fg[0] == 256:
            codes.extend(['38', '5', str(fg[1])])
            current_attrs.add(f'fg:{fg}')
        elif len(fg) == 3:
            codes.extend(['38', '2', str(fg[0]), str(fg[1]), str(fg[2])])
            current_attrs.add(f'fg:{fg}')

    # ---- 背景色 ----
    bg = char_obj.bg
    if isinstance(bg, Default):
        pass
    elif isinstance(bg, str):
        if bg.startswith('bright_'):
            base = bg[7:]
            if base in BRIGHT_BG:
                codes.append(str(BRIGHT_BG[base]))
                current_attrs.add(f'bg:{base}')
        elif bg in ANSI_BG:
            codes.append(str(ANSI_BG[bg]))
            current_attrs.add(f'bg:{bg}')
    elif isinstance(bg, tuple):
        if len(bg) == 2 and bg[0] == 256:
            codes.extend(['48', '5', str(bg[1])])
            current_attrs.add(f'bg:{bg}')
        elif len(bg) == 3:
            codes.extend(['48', '2', str(bg[0]), str(bg[1]), str(bg[2])])
            current_attrs.add(f'bg:{bg}')

    # ---- 判断是否需要重置 + 设置 ----
    ansi_seq = ""
    if previous_attrs != current_attrs:
        ansi_seq += "\033[0m"          # 重置
        if codes:
            ansi_seq += f"\033[{';'.join(codes)}m"  # 重新设置

    ansi_seq += char_obj.data
    return ansi_seq, fg, bg, current_attrs


class PyteCache:
    """
    pyte 终端缓存处理器。

    使用 pyte 模拟终端，缓存 ANSI 输出后的屏幕状态。
    可作为 MessageHandler 的 callback 使用。

    用法::

        cache = PyteCache(cols=120, rows=40)
        handler.add_callback(cache.process)
        screen_text = cache.get_screen()
    """

    def __init__(self, cols: int = 120, rows: int = 40, scrollback: int = 10000):
        import pyte
        self._cols = cols
        self._rows = rows
        self._screen = pyte.Screen(cols, rows)
        self._stream = pyte.Stream(self._screen)
        self._lock = threading.Lock()
        self._scrollback_lines: List[str] = []
        self._scrollback_max = scrollback

    def process(self, text: str):
        """将文本喂入终端模拟器。"""
        with self._lock:
            self._stream.feed(text)
            # 记录从屏幕顶部滚出的行到 scrollback
            # pyte 在内容超过 rows 时会自动上滚
            # 我们不做额外 scrollback 追踪，直接依赖 pyte 的 history

    def get_screen(self) -> str:
        with self._lock:

            screen= screen_buffer_to_ansi_with_attributes(self._screen.buffer,self._cols,self._rows)
            
            x=self._screen.cursor.x+1
            y=self._screen.cursor.y+1
            cursor=f"\033[{y};{x}H"
            return screen+cursor

    def get_scrollback(self) -> str:
        return '';
        """获取回滚缓冲区内容（带 ANSI 转义序列）。"""
        with self._lock:
            if not hasattr(self._screen, "history"):
                return ""
            lines = []
            prev_fg, prev_bg, prev_attrs = None, None, None
            for row in self._screen.history.top:
                line_parts = []
                for col in range(self._cols):
                    char = row[col]
                    seq, prev_fg, prev_bg, prev_attrs = char_to_ansi_sequences(
                        char, prev_fg, prev_bg, prev_attrs
                    )
                    line_parts.append(seq)
                lines.append("".join(line_parts))
            return "\n".join(lines)

    def dump(self) -> str:
        """获取完整终端状态：scrollback + 当前屏幕。"""
        sb = self.get_scrollback()
        screen = self.get_screen()
        if sb:
            return sb + "\n" + screen
        return screen

    def reset(self):
        """重置终端状态。"""
        import pyte
        with self._lock:
            self._screen = pyte.Screen(self._cols, self._rows)
            self._stream = pyte.Stream(self._screen)


class RotatingLog:
    """
    按大小轮换日志处理器。

    当当前日志文件达到 max_size_mb 时，自动轮换：
    - 删除最旧的 .{keep_count} 文件
    - 依次重命名 .{n} -> .{n+1}
    - 当前文件重命名为 .1
    - 创建新的日志文件

    可作为 MessageHandler 的 callback 使用。

    用法::

        log = RotatingLog("./logs", "app.log", max_size_mb=5, keep=3)
        handler.add_callback(log.process)
    """

    def __init__(
        self,
        log_dir: str,
        filename: str = "output.log",
        max_size_mb: float = 5.0,
        keep: int = 3,
    ):
        self._log_dir = log_dir
        self._filename = filename
        self._max_size = int(max_size_mb * 1024 * 1024)
        self._keep = keep
        self._lock = threading.Lock()

        os.makedirs(log_dir, exist_ok=True)
        self._filepath = os.path.join(log_dir, filename)
        self._fh = open(self._filepath, "a", encoding="utf-8")
        self._current_size = (
            os.path.getsize(self._filepath)
            if os.path.exists(self._filepath)
            else 0
        )

    def process(self, text: str):
        """写入文本并在需要时触发轮换。"""
        with self._lock:
            try:
                self._fh.write(text)
                self._fh.flush()
                self._current_size += len(text.encode("utf-8"))
            except Exception:
                pass
            if self._current_size >= self._max_size:
                self._rotate()

    def _rotate(self):
        """执行日志轮换（调用时已持有锁）。"""
        try:
            self._fh.close()
        except Exception:
            pass

        # 删除最旧的备份
        oldest = f"{self._filepath}.{self._keep}"
        if os.path.exists(oldest):
            os.remove(oldest)

        # 依次重命名 .{n} -> .{n+1}
        for i in range(self._keep - 1, 0, -1):
            src = f"{self._filepath}.{i}"
            dst = f"{self._filepath}.{i + 1}"
            if os.path.exists(src):
                os.rename(src, dst)

        # 当前文件 -> .1
        first_backup = f"{self._filepath}.1"
        if os.path.exists(self._filepath):
            os.rename(self._filepath, first_backup)

        # 创建新文件
        self._fh = open(self._filepath, "w", encoding="utf-8")
        self._current_size = 0

    def flush(self):
        """刷新并关闭文件句柄。"""
        with self._lock:
            try:
                self._fh.flush()
                self._fh.close()
            except Exception:
                pass


class ExecutorManager:
    """
    进程执行管理器。

    整合 ProcessExecutor、MessageHandler、PyteCache、RotatingLog，
    提供统一的进程管理接口。

    创建进程时，output 和 error 指向同一个 MessageHandler；
    MessageHandler 下挂 PyteCache（终端状态缓存）和 RotatingLog（持久化日志）。

    用法::

        mgr = ExecutorManager(log_dir="./logs")
        mgr.create_process("my-app", "npm start", cwd="/app")
        # ... 稍后 ...
        info = mgr.sync_process("my-app")
        print(info["screen"])   # pyte 终端快照
        print(info["status"])   # running / finished ...
    """

    def __init__(self, log_dir: str = "logs"):
        self._log_dir = os.path.abspath(log_dir)
        os.makedirs(self._log_dir, exist_ok=True)
        self._executors: Dict[str, ProcessExecutor] = {}
        self._handlers: Dict[str, MessageHandler] = {}
        self._pyte_caches: Dict[str, PyteCache] = {}
        self._rotating_logs: Dict[str, RotatingLog] = {}

    def create_process(
        self,
        process_id: str,
        command,
        cwd: str = None,
        env: dict = None,
        shell: bool = True,
        encoding: str = "utf-8",
        errors: str = "replace",
        pyte_cols: int = 120,
        pyte_rows: int = 40,
        log_max_mb: float = 5.0,
        log_keep: int = 3,
    ) -> str:
        """
        创建进程并搭建消息处理管道。

        Args:
            process_id:  进程唯一标识
            command:     命令 (str 或 list)
            cwd:         工作目录
            env:         环境变量
            shell:       是否通过 shell 执行
            encoding:    编码
            errors:      编码错误处理
            pyte_cols:   pyte 终端列数
            pyte_rows:   pyte 终端行数
            log_max_mb:  日志文件最大 MB
            log_keep:    保留的轮换日志数量

        Returns:
            process_id
        """
        if process_id in self._executors:
            raise ValueError(f"Process '{process_id}' already exists")

        # 消息处理机构：output 和 error 指向同一个 handler
        handler = MessageHandler()
        pyte_cache = PyteCache(cols=pyte_cols, rows=pyte_rows)
        rotating_log = RotatingLog(
            log_dir=self._log_dir,
            filename=f"{process_id}.log",
            max_size_mb=log_max_mb,
            keep=log_keep,
        )

        handler.add_callback(pyte_cache.process)
        handler.add_callback(rotating_log.process)

        executor = ProcessExecutor(
            command=command,
            cwd=cwd,
            env=env,
            shell=shell,
            encoding=encoding,
            errors=errors,
            output_callback=handler.feed,
            error_callback=handler.feed,
        )

        self._executors[process_id] = executor
        self._handlers[process_id] = handler
        self._pyte_caches[process_id] = pyte_cache
        self._rotating_logs[process_id] = rotating_log

        return process_id

    def start_process(self, process_id: str):
        """启动已创建的进程。"""
        executor = self._executors.get(process_id)
        if not executor:
            raise KeyError(f"Process '{process_id}' not found")
        executor.start()

    def stop_process(self, process_id: str, port: Optional[int] = None):
        """终止进程并清理资源。

        终止策略（参考旧版 ServiceProcess.stop）:
        1. 若指定 port，先用 netstat + taskkill 杀死占用端口的外部进程
        2. 向进程发送 terminate 信号，等待最多 5 秒
        3. 超时未退出则强制 kill，再等 2 秒
        4. 排空消息队列，停止消息分发，刷新日志

        Args:
            process_id: 进程唯一标识
            port:       服务端口号，若提供则先查杀端口占用进程
        """
        executor = self._executors.get(process_id)
        if not executor:
            raise KeyError(f"Process '{process_id}' not found")

        # 1. 端口查杀：杀死占用端口的外部进程
        if port:
            port_pid = _find_pid_on_port(port)
            if port_pid:
                try:
                    subprocess.run(
                        ['taskkill', '/F', '/PID', str(port_pid)],
                        capture_output=True, timeout=5, check=True,
                    )
                except subprocess.CalledProcessError as e:
                    raise RuntimeError(
                        f"杀死端口 {port} 占用进程 PID={port_pid} 失败: {e}"
                    )
                except subprocess.TimeoutExpired:
                    raise RuntimeError(
                        f"杀死端口 {port} 占用进程 PID={port_pid} 超时"
                    )
                time.sleep(0.3)

        # 2. terminate + 超时 fallback kill
        if executor.status == "running":
            executor.terminate()
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if executor.status == "finished":
                    break
                time.sleep(0.1)
            if executor.status != "finished":
                executor.kill()
                time.sleep(0.5)

        # 3. 排空消息队列并清理消息/日志资源
        handler = self._handlers.get(process_id)
        if handler:
            handler.drain()
            handler.stop()
        rlog = self._rotating_logs.get(process_id)
        if rlog:
            rlog.flush()

    def write_process(self, process_id: str, data: str):
        """向进程 stdin 写入数据。"""
        executor = self._executors.get(process_id)
        if executor:
            executor.write(data)

    def sync_process(self, process_id: str) -> Dict[str, Any]:
        """
        同步进程状态：
        1. 排空消息处理机构的队列（确保所有 output/error 已被处理）
        2. 从 pyte 缓存获取当前终端快照
        3. 返回完整状态信息

        Returns:
            {
                "process_id": str,
                "pid": int | None,
                "status": "idle" | "pending" | "running" | "finished",
                "exit_code": int | None,
                "command": str,
                "screen": str,       # pyte 当前屏幕
                "scrollback": str,   # pyte 回滚缓冲区
            }
        """
        executor = self._executors.get(process_id)
        if not executor:
            raise KeyError(f"Process '{process_id}' not found")

        handler = self._handlers.get(process_id)
        pyte_cache = self._pyte_caches.get(process_id)

        # 1. 排空消息队列，确保所有输出已被 pyte / log 处理
        if handler:
            handler.drain()

        # 2. 从 pyte 获取当时的终端状态
        screen = pyte_cache.get_screen() if pyte_cache else ""
        scrollback = pyte_cache.get_scrollback() if pyte_cache else ""

        info = executor.get_info()
        info["process_id"] = process_id
        info["screen"] = screen
        info["scrollback"] = scrollback
        return info

    def get_screen(self, process_id: str) -> str:
        """获取指定进程的 pyte 终端屏幕快照。"""
        cache = self._pyte_caches.get(process_id)
        if not cache:
            raise KeyError(f"Process '{process_id}' not found")
        handler = self._handlers.get(process_id)
        if handler:
            handler.drain()
        return cache.get_screen()

    def get_scrollback(self, process_id: str) -> str:
        """获取指定进程的 pyte 回滚缓冲区。"""
        cache = self._pyte_caches.get(process_id)
        if not cache:
            raise KeyError(f"Process '{process_id}' not found")
        handler = self._handlers.get(process_id)
        if handler:
            handler.drain()
        return cache.get_scrollback()

    def dump_terminal(self, process_id: str) -> str:
        """获取指定进程的完整终端内容（scrollback + screen）。"""
        cache = self._pyte_caches.get(process_id)
        if not cache:
            raise KeyError(f"Process '{process_id}' not found")
        handler = self._handlers.get(process_id)
        if handler:
            handler.drain()
        return cache.dump()

    def get_executor(self, process_id: str) -> Optional[ProcessExecutor]:
        """获取底层的 ProcessExecutor 实例。"""
        return self._executors.get(process_id)

    def get_handler(self, process_id: str) -> Optional[MessageHandler]:
        """获取底层的 MessageHandler 实例。"""
        return self._handlers.get(process_id)

    def list_processes(self) -> List[Dict[str, Any]]:
        """列出所有进程的状态信息。"""
        result = []
        for pid, executor in self._executors.items():
            info = executor.get_info()
            info["process_id"] = pid
            result.append(info)
        return result

    def remove_process(self, process_id: str, port: Optional[int] = None):
        """停止进程并移除所有关联资源。

        Args:
            process_id: 进程唯一标识
            port:       服务端口号，传递给 stop_process
        """
        self.stop_process(process_id, port=port)
        self._handlers.pop(process_id, None)
        self._rotating_logs.pop(process_id, None)
        self._pyte_caches.pop(process_id, None)
        self._executors.pop(process_id, None)

    def __del__(self):
        for handler in self._handlers.values():
            try:
                handler.stop()
            except Exception:
                pass
        for rlog in self._rotating_logs.values():
            try:
                rlog.flush()
            except Exception:
                pass
