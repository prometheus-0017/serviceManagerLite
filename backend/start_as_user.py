import ctypes
import sys
from ctypes import wintypes

# Windows API 常量
LOGON_WITH_PROFILE = 0x00000001


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("nLength", wintypes.DWORD),
        ("lpSecurityDescriptor", wintypes.LPVOID),
        ("bInheritHandle", wintypes.BOOL),
    ]


class STARTUPINFO(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


STARTF_USESTDHANDLES = 0x00000100


def run_as_user(username, password, domain, command):
    """以指定用户身份启动进程，捕获并返回 stdout 输出。"""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    # 创建可继承的管道用于捕获输出
    sa = SECURITY_ATTRIBUTES()
    sa.nLength = ctypes.sizeof(SECURITY_ATTRIBUTES)
    sa.bInheritHandle = True
    sa.lpSecurityDescriptor = None

    hReadPipe = wintypes.HANDLE()
    hWritePipe = wintypes.HANDLE()

    if not kernel32.CreatePipe(ctypes.byref(hReadPipe), ctypes.byref(hWritePipe), ctypes.byref(sa), 0):
        raise OSError(f"CreatePipe 失败, 错误码: {ctypes.get_last_error()}")

    # 确保读端不被子进程继承
    kernel32.SetHandleInformation(hReadPipe, 1, 0)  # 清除 HANDLE_FLAG_INHERIT

    # 设置 STARTUPINFO，将 stdout 和 stderr 重定向到管道写端
    startup_info = STARTUPINFO()
    startup_info.cb = ctypes.sizeof(STARTUPINFO)
    startup_info.dwFlags = STARTF_USESTDHANDLES
    startup_info.hStdOutput = hWritePipe
    startup_info.hStdError = hWritePipe

    process_info = PROCESS_INFORMATION()

    # 使用 CreateProcessWithLogonW 以指定用户身份启动进程
    result = advapi32.CreateProcessWithLogonW(
        ctypes.c_wchar_p(username),
        ctypes.c_wchar_p(domain),
        ctypes.c_wchar_p(password),
        LOGON_WITH_PROFILE,
        None,
        ctypes.c_wchar_p(command),
        0,
        None,
        None,
        ctypes.byref(startup_info),
        ctypes.byref(process_info),
    )

    if not result:
        error = ctypes.get_last_error()
        kernel32.CloseHandle(hReadPipe)
        kernel32.CloseHandle(hWritePipe)
        raise OSError(f"CreateProcessWithLogonW 失败, 错误码: {error}")

    # 关闭父进程中管道的写端，这样 ReadFile 才能正确返回
    kernel32.CloseHandle(hWritePipe)

    # 等待进程结束
    kernel32.WaitForSingleObject(process_info.hProcess, 0xFFFFFFFF)

    # 从管道读取输出
    buf_size = 4096
    output = b""
    while True:
        buf = ctypes.create_string_buffer(buf_size)
        bytes_read = wintypes.DWORD()
        success = kernel32.ReadFile(hReadPipe, buf, buf_size, ctypes.byref(bytes_read), None)
        if not success or bytes_read.value == 0:
            break
        output += buf.raw[:bytes_read.value]

    # 获取退出码
    exit_code = wintypes.DWORD()
    kernel32.GetExitCodeProcess(process_info.hProcess, ctypes.byref(exit_code))

    # 关闭所有句柄
    kernel32.CloseHandle(hReadPipe)
    kernel32.CloseHandle(process_info.hProcess)
    kernel32.CloseHandle(process_info.hThread)

    return exit_code.value, output.decode("utf-8", errors="replace").strip()


def main():
    username = "tff"
    password = input("请输入 tff 用户的密码: ")
    domain = "."  # 本地机器

    command = "cmd.exe /c whoami"

    print(f"\n正在以用户 '{username}' 的身份运行 whoami ...\n")

    try:
        exit_code, output = run_as_user(username, password, domain, command)
        print(f"whoami 输出: {output}")
        print(f"进程退出码: {exit_code}")
    except OSError as e:
        print(f"启动进程失败: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
