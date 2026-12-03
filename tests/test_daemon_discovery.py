"""daemon 自动发现的隔离集成测试，使用临时数据库与模拟进程。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from daemon import Daemon
from process_scan import AgentProcess
from registry import SessionRegistry


class FakeProcess:
    """仅提供 auto-discovery 需要的异步 communicate 接口。"""

    def __init__(self, output: str) -> None:
        self._output = output.encode()

    async def communicate(self) -> tuple[bytes, bytes]:
        return self._output, b""


class DaemonDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        registry_path = Path(self._temp_dir.name) / "sessions.db"
        self.registry = SessionRegistry(registry_path)
        self.daemon = Daemon.__new__(Daemon)
        self.daemon.registry = self.registry
        self._insert(10094, "stopped", "ttys001")
        self._insert(99053, "idle", "ttys004")
        self._insert(85676, "stopped", "ttys012", user_stopped=True)
        self.processes = [
            AgentProcess(61454, "ttys015", "claude", background=True),
            AgentProcess(10094, "ttys001", "claude"),
            AgentProcess(99053, "ttys004", "claude"),
            AgentProcess(85676, "ttys012", "claude"),
        ]

    def tearDown(self) -> None:
        self._temp_dir.cleanup()

    def _insert(self, pid: int, status: str, tty: str, user_stopped: bool = False) -> None:
        session_id = f"session-{pid}"
        self.registry.register(
            session_id, f"claude-test-{pid}",
            name="test", pid=pid, cwd="/Users/dp/repo",
            tags={"tty": tty, "user_stopped": user_stopped},
            session_type="terminal",
        )
        self.registry.update_status(session_id, status)

    async def test_discovery_preserves_registry_semantics(self) -> None:
        async def execute(*_args: object, **_kwargs: object) -> FakeProcess:
            args = [str(arg) for arg in _args]
            if args[:3] == ["ps", "-eo", "pid,ppid,comm"]:
                return FakeProcess("  PID  PPID COMM\n")
            if args[:2] == ["lsof", "-p"]:
                return FakeProcess(f"p{args[2]}\nn/Users/dp/repo\n")
            if args[-1] == "ppid=":
                return FakeProcess("1\n")
            return FakeProcess("zsh\n")

        with patch("daemon.scan_agent_processes", return_value=self.processes), \
                patch("daemon.asyncio.create_subprocess_exec", side_effect=execute):
            await self.daemon._auto_discover_claude_processes([])
            await self.daemon._auto_discover_claude_processes([])

        rows = self.registry.list()
        self.assertEqual(len(rows), 4)
        self.assertEqual(self.registry.get("session-10094")["status"], "running")
        self.assertEqual(self.registry.get("session-99053")["status"], "idle")
        user_stopped = self.registry.get("session-85676")
        self.assertEqual(user_stopped["status"], "stopped")
        self.assertIn("user_stopped", user_stopped["tags"])
        background = [row for row in rows if row["pid"] == 61454]
        self.assertEqual(len(background), 1)
        self.assertEqual(background[0]["agent"], "claude")
        self.assertEqual(background[0]["session_type"], "terminal")
        self.assertIn("auto_discovered", background[0]["tags"])
        self.assertIn("tty", background[0]["tags"])


if __name__ == "__main__":
    unittest.main()
