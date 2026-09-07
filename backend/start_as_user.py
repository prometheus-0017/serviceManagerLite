import ctypes
import sys
from ctypes import wintypes

# Windows API 常量
LOGON_WITH_PROFILE = 0x00000001
CREATE_UNICODE_ENVIRONMENT = 0x00000400
WTS_CURRENT_SERVER_HANDLE = 0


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


class WTS_SESSION_INFO(ctypes.Structure):
    _fields_ = [
        ("SessionId", wintypes.DWORD),
        ("pWinStationName", wintypes.LPWSTR),
        ("State", wintypes.DWORD),
    ]


class PROFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("lpUserName", wintypes.LPWSTR),
        ("lpProfilePath", wintypes.LPWSTR),
        ("lpDefaultPath", wintypes.LPWSTR),
        ("lpServerName", wintypes.LPWSTR),
        ("lpPolicyPath", wintypes.LPWSTR),
        ("hProfile", wintypes.HANDLE),
    ]


STARTF_USESTDHANDLES = 0x00000100


def _get_token_username(hToken):
    """从 token 句柄获取用户名。"""
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    TokenUser = 1
    buf_size = wintypes.DWORD()

    # 第一次调用获取所需缓冲区大小
    advapi32.GetTokenInformation(hToken, TokenUser, None, 0, ctypes.byref(buf_size))

    buf = ctypes.create_string_buffer(buf_size.value)
    if not advapi32.GetTokenInformation(hToken, TokenUser, buf, buf_size.value, ctypes.byref(buf_size)):
        return None

    class TOKEN_USER(ctypes.Structure):
        _fields_ = [("Sid", wintypes.LPVOID)]

    token_user = TOKEN_USER.from_buffer_copy(buf)

    name_buf = ctypes.create_unicode_buffer(256)
    name_len = wintypes.DWORD(256)
    domain_buf = ctypes.create_unicode_buffer(256)
    domain_len = wintypes.DWORD(256)
    sid_name_use = wintypes.DWORD()

    if advapi32.LookupAccountSidW(
        None, token_user.Sid,
        name_buf, ctypes.byref(name_len),
        domain_buf, ctypes.byref(domain_len),
        ctypes.byref(sid_name_use)
    ):
        return name_buf.value
    return None


def _find_user_session_id(username):
    """枚举终端服务会话，找到指定用户名的活跃会话 ID。"""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)

    pSessionInfo = ctypes.POINTER(WTS_SESSION_INFO)()
    session_count = wintypes.DWORD()

    if not wtsapi32.WTSEnumerateSessionsW(
        WTS_CURRENT_SERVER_HANDLE, 0, 1,
        ctypes.byref(pSessionInfo), ctypes.byref(session_count)
    ):
        raise OSError(f"WTSEnumerateSessions 失败, 错误码: {ctypes.get_last_error()}")

    target_session_id = None
    try:
        for i in range(session_count.value):
            session = pSessionInfo[i]
            # 尝试打开该会话的 token 来检查用户名
            hToken = wintypes.HANDLE()
            if not wtsapi32.WTSQueryUserToken(session.SessionId, ctypes.byref(hToken)):
                continue
            try:
                token_user = _get_token_username(hToken)
                if token_user and token_user.lower() == username.lower():
                    target_session_id = session.SessionId
                    break
            finally:
                kernel32.CloseHandle(hToken)
    finally:
        wtsapi32.WTSFreeMemory(ctypes.cast(pSessionInfo, ctypes.c_void_p))

    return target_session_id


def _create_process_with_token(hPrimaryToken, username, command, hImpersonationToken=None):
    """使用已有的 Primary Token 创建进程，连接到用户的交互式桌面。"""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    userenv = ctypes.WinDLL("userenv", use_last_error=True)

    # 创建用户环境块
    pEnv = None
    if hImpersonationToken:
        pEnv = ctypes.c_void_p()
        if not userenv.CreateEnvironmentBlock(ctypes.byref(pEnv), hImpersonationToken, False):
            pEnv = None

    # 创建可继承的管道用于捕获输出
    sa = SECURITY_ATTRIBUTES()
    sa.nLength = ctypes.sizeof(SECURITY_ATTRIBUTES)
    sa.bInheritHandle = True
    sa.lpSecurityDescriptor = None

    hReadPipe = wintypes.HANDLE()
    hWritePipe = wintypes.HANDLE()

    if not kernel32.CreatePipe(ctypes.byref(hReadPipe), ctypes.byref(hWritePipe), ctypes.byref(sa), 0):
        if pEnv:
            userenv.DestroyEnvironmentBlock(pEnv)
        raise OSError(f"CreatePipe 失败, 错误码: {ctypes.get_last_error()}")

    kernel32.SetHandleInformation(hReadPipe, 1, 0)

    # 关键: lpDesktop 指定窗口站和桌面，让进程能连接到用户的交互式桌面
    startup_info = STARTUPINFO()
    startup_info.cb = ctypes.sizeof(STARTUPINFO)
    startup_info.lpDesktop = "winsta0\\default"
    startup_info.dwFlags = STARTF_USESTDHANDLES
    startup_info.hStdOutput = hWritePipe
    startup_info.hStdError = hWritePipe

    process_info = PROCESS_INFORMATION()
    cmd_buf = ctypes.create_unicode_buffer(command)

    result = advapi32.CreateProcessAsUserW(
        hPrimaryToken,
        None,
        cmd_buf,
        None,
        None,
        True,
        CREATE_UNICODE_ENVIRONMENT,
        pEnv,
        None,
        ctypes.byref(startup_info),
        ctypes.byref(process_info),
    )

    if not result:
        error = ctypes.get_last_error()
        kernel32.CloseHandle(hReadPipe)
        kernel32.CloseHandle(hWritePipe)
        if pEnv:
            userenv.DestroyEnvironmentBlock(pEnv)
        raise OSError(f"CreateProcessAsUser 失败, 错误码: {error}")

    if pEnv:
        userenv.DestroyEnvironmentBlock(pEnv)

    # 关闭写端，让 ReadFile 能正确返回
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

    exit_code = wintypes.DWORD()
    kernel32.GetExitCodeProcess(process_info.hProcess, ctypes.byref(exit_code))

    kernel32.CloseHandle(hReadPipe)
    kernel32.CloseHandle(process_info.hProcess)
    kernel32.CloseHandle(process_info.hThread)

    return exit_code.value, output.decode("utf-8", errors="replace").strip()


def _create_process_with_logon(username, password, domain, command):
    """降级方案: 使用 CreateProcessWithLogonW 创建进程（无需用户活跃会话）。

    注意: 此方式会创建新的登录会话，进程无法直接与用户已有的桌面窗口交互。
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    sa = SECURITY_ATTRIBUTES()
    sa.nLength = ctypes.sizeof(SECURITY_ATTRIBUTES)
    sa.bInheritHandle = True
    sa.lpSecurityDescriptor = None

    hReadPipe = wintypes.HANDLE()
    hWritePipe = wintypes.HANDLE()

    if not kernel32.CreatePipe(ctypes.byref(hReadPipe), ctypes.byref(hWritePipe), ctypes.byref(sa), 0):
        raise OSError(f"CreatePipe 失败, 错误码: {ctypes.get_last_error()}")

    kernel32.SetHandleInformation(hReadPipe, 1, 0)

    startup_info = STARTUPINFO()
    startup_info.cb = ctypes.sizeof(STARTUPINFO)
    startup_info.dwFlags = STARTF_USESTDHANDLES
    startup_info.hStdOutput = hWritePipe
    startup_info.hStdError = hWritePipe

    process_info = PROCESS_INFORMATION()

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

    kernel32.CloseHandle(hWritePipe)
    kernel32.WaitForSingleObject(process_info.hProcess, 0xFFFFFFFF)

    buf_size = 4096
    output = b""
    while True:
        buf = ctypes.create_string_buffer(buf_size)
        bytes_read = wintypes.DWORD()
        success = kernel32.ReadFile(hReadPipe, buf, buf_size, ctypes.byref(bytes_read), None)
        if not success or bytes_read.value == 0:
            break
        output += buf.raw[:bytes_read.value]

    exit_code = wintypes.DWORD()
    kernel32.GetExitCodeProcess(process_info.hProcess, ctypes.byref(exit_code))

    kernel32.CloseHandle(hReadPipe)
    kernel32.CloseHandle(process_info.hProcess)
    kernel32.CloseHandle(process_info.hThread)

    return exit_code.value, output.decode("utf-8", errors="replace").strip()


def run_as_user(username, password, domain, command):
    """以指定用户身份启动进程。

    优先策略: 查找目标用户的活跃会话，通过 WTSQueryUserToken 获取 token，
    使用 CreateProcessAsUser 在用户的会话中创建进程，并指定 lpDesktop 为
    交互式窗口站，使进程能与用户桌面窗口交互。

    降级策略: 如果目标用户没有活跃的交互式会话，则降级使用 CreateProcessWithLogonW
    创建新登录会话来运行进程。此方式无法与用户已有桌面交互，但进程仍可正常执行。
    """
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    userenv = ctypes.WinDLL("userenv", use_last_error=True)

    # 尝试查找目标用户的活跃会话
    session_id = _find_user_session_id(username)

    if session_id is not None:
        # 优先策略: 从已有会话获取 token，连接到用户桌面
        try:
            hUserToken = wintypes.HANDLE()
            if not wtsapi32.WTSQueryUserToken(session_id, ctypes.byref(hUserToken)):
                raise OSError(f"WTSQueryUserToken 失败 (session={session_id})")

            try:
                # 复制为 Primary Token
                hPrimaryToken = wintypes.HANDLE()
                if not advapi32.DuplicateTokenEx(
                    hUserToken, 0, None,
                    2,  # SecurityImpersonation
                    1,  # TokenPrimary
                    ctypes.byref(hPrimaryToken)
                ):
                    raise OSError(f"DuplicateTokenEx 失败, 错误码: {ctypes.get_last_error()}")

                # 创建 impersonation token 用于加载用户配置和环境
                hImpersonationToken = wintypes.HANDLE()
                if advapi32.DuplicateToken(hPrimaryToken, 2, ctypes.byref(hImpersonationToken)):
                    # 加载用户配置文件
                    profile_info = PROFILEINFOW()
                    profile_info.dwSize = ctypes.sizeof(PROFILEINFOW)
                    profile_info.lpUserName = ctypes.c_wchar_p(username)
                    userenv.LoadUserProfileW(hImpersonationToken, ctypes.byref(profile_info))

                    try:
                        exit_code, output = _create_process_with_token(
                            hPrimaryToken, username, command, hImpersonationToken
                        )
                        return exit_code, output
                    finally:
                        kernel32.CloseHandle(hImpersonationToken)
                        kernel32.CloseHandle(hPrimaryToken)
                else:
                    # impersonation 失败，仍尝试不带环境块创建
                    try:
                        exit_code, output = _create_process_with_token(
                            hPrimaryToken, username, command, None
                        )
                        return exit_code, output
                    finally:
                        kernel32.CloseHandle(hPrimaryToken)
            finally:
                kernel32.CloseHandle(hUserToken)
        except OSError as e:
            # 优先策略失败，打印警告后降级
            print(f"[警告] 从会话 {session_id} 创建进程失败 ({e})，降级使用 CreateProcessWithLogonW")
    else:
        # 没有活跃会话，降级处理
        print(f"[提示] 未找到用户 '{username}' 的活跃会话，使用 CreateProcessWithLogonW 降级方案")

    # 降级策略: CreateProcessWithLogonW
    return _create_process_with_logon(username, password, domain, command)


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
