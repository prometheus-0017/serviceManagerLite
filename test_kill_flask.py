"""
测试脚本：验证 kill Flask 进程的功能是否正常。

测试场景：
1. 启动一个 Flask 进程
2. 验证进程正在运行
3. 停止进程
4. 验证进程已被杀死
5. 测试带端口的进程杀死功能
"""
import subprocess
import time
import sys
import os
import signal

# 添加 backend 目录到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

from process_manager import ExecutorManager, _find_pid_on_port


def test_kill_flask_basic():
    """测试基本 kill Flask 进程功能"""
    print("=" * 60)
    print("测试 1: 基本 Flask 进程启动和停止")
    print("=" * 60)
    
    # 创建 ExecutorManager
    log_dir = os.path.join(os.path.dirname(__file__), 'backend', 'test_logs')
    em = ExecutorManager(log_dir=log_dir)
    
    # 创建一个简单的 Flask 测试应用命令
    flask_cmd = """
from flask import Flask
app = Flask(__name__)

@app.route('/')
def hello():
    return 'Hello, World!'

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001)
"""
    
    # 写入临时文件
    test_flask_file = os.path.join(os.path.dirname(__file__), 'backend', 'test_flask_app.py')
    with open(test_flask_file, 'w', encoding='utf-8') as f:
        f.write(flask_cmd)
    
    try:
        # 创建并启动进程
        process_id = "test_flask_1"
        print(f"[1] 创建进程: {process_id}")
        em.create_process(
            process_id=process_id,
            command=f"python {test_flask_file}",
            cwd=os.path.join(os.path.dirname(__file__), 'backend'),
        )
        
        print(f"[2] 启动进程...")
        em.start_process(process_id)
        
        # 等待进程启动
        print("[3] 等待进程启动...")
        time.sleep(3)
        
        # 检查进程状态
        info = em.sync_process(process_id)
        print(f"[4] 进程状态: {info['status']}")
        print(f"    PID: {info['pid']}")
        print(f"    Exit Code: {info['exit_code']}")
        
        assert info['status'] == 'running', f"进程应该正在运行，但状态是: {info['status']}"
        assert info['pid'] is not None, "PID 不应该为空"
        
        # 停止进程
        print("[5] 停止进程...")
        em.stop_process(process_id)
        
        # 等待进程停止
        time.sleep(2)
        
        # 再次检查状态
        info = em.sync_process(process_id)
        print(f"[6] 停止后状态: {info['status']}")
        print(f"    Exit Code: {info['exit_code']}")
        
        assert info['status'] == 'finished', f"进程应该已结束，但状态是: {info['status']}"
        
        print("✓ 测试 1 通过: Flask 进程可以被正常启动和停止")
        
    finally:
        # 清理
        em.remove_process(process_id)
        if os.path.exists(test_flask_file):
            os.remove(test_flask_file)


def test_kill_flask_with_port():
    """测试带端口查杀的 Flask 进程"""
    print("\n" + "=" * 60)
    print("测试 2: 带端口查杀的 Flask 进程停止")
    print("=" * 60)
    
    log_dir = os.path.join(os.path.dirname(__file__), 'backend', 'test_logs')
    em = ExecutorManager(log_dir=log_dir)
    
    # 创建 Flask 应用（使用特定端口）
    flask_cmd = """
from flask import Flask
app = Flask(__name__)

@app.route('/')
def hello():
    return 'Hello from port 5002!'

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002)
"""
    
    test_flask_file = os.path.join(os.path.dirname(__file__), 'backend', 'test_flask_app2.py')
    with open(test_flask_file, 'w', encoding='utf-8') as f:
        f.write(flask_cmd)
    
    process_id = "test_flask_2"
    port = 5002
    
    try:
        # 启动进程
        print(f"[1] 创建并启动进程 (端口 {port})...")
        em.create_process(
            process_id=process_id,
            command=f"python {test_flask_file}",
            cwd=os.path.join(os.path.dirname(__file__), 'backend'),
        )
        em.start_process(process_id)
        
        # 等待进程启动并绑定端口
        print("[2] 等待进程启动并绑定端口...")
        time.sleep(3)
        
        # 检查端口是否被占用
        pid_on_port = _find_pid_on_port(port)
        print(f"[3] 占用端口 {port} 的 PID: {pid_on_port}")
        
        info = em.sync_process(process_id)
        print(f"[4] 进程状态: {info['status']}")
        assert info['status'] == 'running', f"进程应该正在运行"
        
        # 使用端口参数停止进程
        print(f"[5] 停止进程（带端口查杀 port={port}）...")
        em.stop_process(process_id, port=port)
        
        # 等待进程停止
        time.sleep(2)
        
        # 检查进程状态
        info = em.sync_process(process_id)
        print(f"[6] 停止后状态: {info['status']}")
        
        # 检查端口是否已释放
        pid_on_port_after = _find_pid_on_port(port)
        print(f"[7] 停止后端口 {port} 的 PID: {pid_on_port_after}")
        
        assert info['status'] == 'finished', f"进程应该已结束"
        assert pid_on_port_after is None, f"端口 {port} 应该已被释放"
        
        print("✓ 测试 2 通过: 带端口的 Flask 进程可以被正确停止并释放端口")
        
    finally:
        # 清理
        try:
            em.remove_process(process_id, port=port)
        except:
            pass
        if os.path.exists(test_flask_file):
            try:
                os.remove(test_flask_file)
            except:
                pass


def test_kill_external_process():
    """测试杀死外部 Flask 进程（非本程序启动的）"""
    print("\n" + "=" * 60)
    print("测试 3: 杀死外部 Flask 进程")
    print("=" * 60)
    
    # 手动启动一个 Flask 进程
    flask_cmd = """
from flask import Flask
app = Flask(__name__)

@app.route('/')
def hello():
    return 'External Flask App'

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5003)
"""
    
    test_flask_file = os.path.join(os.path.dirname(__file__), 'backend', 'test_flask_app3.py')
    with open(test_flask_file, 'w', encoding='utf-8') as f:
        f.write(flask_cmd)
    
    port = 5003
    
    try:
        # 使用 subprocess 启动外部进程
        print(f"[1] 启动外部 Flask 进程 (端口 {port})...")
        external_process = subprocess.Popen(
            [sys.executable, test_flask_file],
            cwd=os.path.join(os.path.dirname(__file__), 'backend'),
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        )
        
        # 等待进程启动
        print("[2] 等待外部进程启动...")
        time.sleep(3)
        
        # 检查端口
        pid_on_port = _find_pid_on_port(port)
        print(f"[3] 占用端口 {port} 的 PID: {pid_on_port}")
        print(f"    外部进程 PID: {external_process.pid}")
        
        assert pid_on_port is not None, f"端口 {port} 应该被占用"
        
        # 使用 ExecutorManager 停止进程（通过端口查杀）
        log_dir = os.path.join(os.path.dirname(__file__), 'backend', 'test_logs')
        em = ExecutorManager(log_dir=log_dir)
        
        # 创建一个虚拟进程来执行端口查杀
        process_id = "test_external"
        em.create_process(
            process_id=process_id,
            command="dummy",
            cwd=os.path.join(os.path.dirname(__file__), 'backend'),
        )
        
        print(f"[4] 通过端口查杀停止外部进程...")
        em.stop_process(process_id, port=port)
        
        # 等待进程停止
        time.sleep(2)
        
        # 检查端口是否已释放
        pid_on_port_after = _find_pid_on_port(port)
        print(f"[5] 停止后端口 {port} 的 PID: {pid_on_port_after}")
        
        # 检查外部进程是否已结束
        poll_result = external_process.poll()
        print(f"[6] 外部进程 poll() 结果: {poll_result}")
        
        assert pid_on_port_after is None, f"端口 {port} 应该已被释放"
        assert poll_result is not None, f"外部进程应该已结束"
        
        print("✓ 测试 3 通过: 外部 Flask 进程可以通过端口查杀被正确杀死")
        
    finally:
        # 确保清理外部进程
        try:
            if 'external_process' in locals():
                external_process.kill()
                external_process.wait(timeout=2)
        except:
            pass
        
        # 强制释放端口
        try:
            pid_on_port = _find_pid_on_port(port)
            if pid_on_port:
                subprocess.run(['taskkill', '/F', '/PID', str(pid_on_port)], 
                             capture_output=True, timeout=5)
        except:
            pass
        
        if os.path.exists(test_flask_file):
            try:
                os.remove(test_flask_file)
            except:
                pass


def test_force_kill():
    """测试强制杀死不响应的进程"""
    print("\n" + "=" * 60)
    print("测试 4: 强制杀死不响应的进程")
    print("=" * 60)
    
    log_dir = os.path.join(os.path.dirname(__file__), 'backend', 'test_logs')
    em = ExecutorManager(log_dir=log_dir)
    
    # 创建一个会忽略 terminate 信号的 Flask 应用
    flask_cmd = """
from flask import Flask
import signal
import sys

# 忽略 SIGTERM
def handler(signum, frame):
    print(f"收到信号 {signum}，但忽略它")

if sys.platform != 'win32':
    signal.signal(signal.SIGTERM, handler)

app = Flask(__name__)

@app.route('/')
def hello():
    return 'Stubborn process'

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5004)
"""
    
    test_flask_file = os.path.join(os.path.dirname(__file__), 'backend', 'test_flask_app4.py')
    with open(test_flask_file, 'w', encoding='utf-8') as f:
        f.write(flask_cmd)
    
    process_id = "test_flask_4"
    port = 5004
    
    try:
        # 启动进程
        print(f"[1] 启动顽固进程 (端口 {port})...")
        em.create_process(
            process_id=process_id,
            command=f"python {test_flask_file}",
            cwd=os.path.join(os.path.dirname(__file__), 'backend'),
        )
        em.start_process(process_id)
        
        # 等待启动
        time.sleep(3)
        
        info = em.sync_process(process_id)
        print(f"[2] 进程状态: {info['status']}")
        assert info['status'] == 'running', "进程应该正在运行"
        
        # 停止进程（会先尝试 terminate，超时后强制 kill）
        print("[3] 停止进程（应该触发强制 kill）...")
        em.stop_process(process_id, port=port)
        
        time.sleep(2)
        
        # 检查状态
        info = em.sync_process(process_id)
        print(f"[4] 停止后状态: {info['status']}")
        
        # 检查端口
        pid_on_port = _find_pid_on_port(port)
        print(f"[5] 端口 {port} 状态: {pid_on_port}")
        
        assert info['status'] == 'finished', "进程应该已结束"
        assert pid_on_port is None, f"端口 {port} 应该已被释放"
        
        print("✓ 测试 4 通过: 顽固进程可以被强制杀死")
        
    finally:
        try:
            em.remove_process(process_id, port=port)
        except:
            pass
        
        # 强制清理端口
        try:
            pid_on_port = _find_pid_on_port(port)
            if pid_on_port:
                subprocess.run(['taskkill', '/F', '/PID', str(pid_on_port)], 
                             capture_output=True, timeout=5)
        except:
            pass
        
        if os.path.exists(test_flask_file):
            try:
                os.remove(test_flask_file)
            except:
                pass


def main():
    """运行所有测试"""
    print("\n" + "=" * 60)
    print("开始测试 Kill Flask 进程功能")
    print("=" * 60)
    
    tests = [
        test_kill_flask_basic,
        test_kill_flask_with_port,
        test_kill_external_process,
        test_force_kill,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            print(f"\n✗ 测试失败: {e}")
            failed += 1
        except Exception as e:
            print(f"\n✗ 测试出错: {e}")
            import traceback
            traceback.print_exc()
            failed += 1
    
    print("\n" + "=" * 60)
    print(f"测试完成: {passed} 通过, {failed} 失败")
    print("=" * 60)
    
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
