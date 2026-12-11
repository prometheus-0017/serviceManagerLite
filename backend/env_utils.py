"""
环境变量读取与展开工具。

从 Windows 注册表读取系统级和用户级环境变量，展开其中的 %VAR% 引用，
并构建供子进程使用的完整环境变量字典。
"""
import os
import re
from typing import Dict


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


def build_full_env() -> Dict[str, str]:
    """构建完整的环境变量字典：当前进程环境 + 注册表展开后的变量覆盖。"""
    env = dict(os.environ)
    if os.name == "nt":
        raw = _read_registry_env()
        if raw:
            expanded = _expand_env_vars(raw)
            env.update(expanded)
    return env
