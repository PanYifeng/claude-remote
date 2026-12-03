"""识别并扫描可被远程控制的 agent 进程。"""

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Optional

logger = logging.getLogger(__name__)

_AGENT_NAMES = {"claude", "opencode"}
_BACKGROUND_MODE = "bg-spare"
_NO_TTY = "??"


@dataclass(frozen=True)
class AgentProcess:
    """系统进程中的 agent 身份信息。"""

    pid: int
    tty: str
    agent: str
    background: bool = False


def agent_from_comm(comm: str) -> Optional[str]:
    """从 ps comm 中识别 agent，排除宿主及其他形似命令。"""
    parts = comm.strip().split()
    if not parts:
        return None
    executable = PurePosixPath(parts[0]).name
    if executable not in _AGENT_NAMES:
        return None
    if len(parts) == 1:
        return executable
    if executable == "claude" and parts[1:] == [_BACKGROUND_MODE]:
        return executable
    return None


def is_auxiliary_command(command: str) -> bool:
    """识别 agent 自身的 daemon 辅助进程，不把它当用户会话。"""
    parts = command.strip().split()
    if not parts or PurePosixPath(parts[0]).name not in _AGENT_NAMES:
        return False
    return parts[1:3] == ["daemon", "run"]


def parse_ps_output(output: str, require_tty: bool = False) -> list[AgentProcess]:
    """解析 ps 输出，并按 PID 去重。"""
    processes: dict[int, AgentProcess] = {}
    for line in output.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) != 3 or not parts[0].isdigit():
            continue
        tty, comm = parts[1:]
        if require_tty and (not tty or tty == _NO_TTY):
            continue
        agent = agent_from_comm(comm)
        if agent:
            pid = int(parts[0])
            processes[pid] = AgentProcess(
                pid=pid, tty=tty, agent=agent,
                background=comm.strip().split()[-1] == _BACKGROUND_MODE,
            )
    return list(processes.values())


def _has_claude_session(pid: int) -> bool:
    """后台 spare 只有已绑定 Claude 会话时才纳入发现。"""
    state_path = Path.home() / ".claude" / "sessions" / f"{pid}.json"
    try:
        with state_path.open(encoding="utf-8") as state_file:
            state = json.load(state_file)
        return isinstance(state, dict) and bool(state.get("sessionId"))
    except (OSError, ValueError, TypeError):
        return False


def scan_agent_processes(require_tty: bool = False) -> list[AgentProcess]:
    """扫描 agent 进程；无 TTY 策略由调用方决定。"""
    try:
        result = subprocess.run(
            ["ps", "-eo", "pid,tty,comm"],
            capture_output=True, text=True, timeout=5, check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("Agent process scan failed: %s", exc)
        return []
    processes = parse_ps_output(result.stdout, require_tty=require_tty)
    return [
        process for process in processes
        if process.agent == "opencode" or not process.background
        or _has_claude_session(process.pid)
    ]
