"""进程发现与用户停止标记的回归测试。"""

import runpy
import subprocess
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from process_scan import (
    AgentProcess, agent_from_comm, is_auxiliary_command,
    parse_ps_output, scan_agent_processes,
)
from registry import is_user_stopped


class ProcessNameTests(unittest.TestCase):
    def test_supported_command_forms(self) -> None:
        cases = {
            "claude": "claude",
            "claude bg-spare": "claude",
            "/Users/dp/.local/bin/claude": "claude",
            "/Users/dp/.local/bin/claude bg-spare": "claude",
            "opencode": "opencode",
            "/opt/opencode": "opencode",
            "": None,
            "claude bg-pty-ho": None,
            "claude --help": None,
            "opencode --help": None,
            "claude-helper": None,
            "/bin/my-claude": None,
            "zsh -c claude": None,
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(agent_from_comm(command), expected)
    def test_auxiliary_process_is_excluded(self) -> None:
        command = "/Users/dp/.local/bin/claude daemon run --origin transient"
        self.assertTrue(is_auxiliary_command(command))
        self.assertTrue(is_auxiliary_command("claude daemon run"))
        self.assertFalse(is_auxiliary_command("claude --continue"))
        self.assertFalse(is_auxiliary_command("zsh -c 'claude daemon run'"))

        script = Path(__file__).resolve().parent.parent / "scan-existing"
        namespace = runpy.run_path(str(script))
        find_processes = namespace["find_claude_processes"]
        process = AgentProcess(7750, "??", "claude")
        details = {"pid": 7750, "cmd": command}
        replacements = {
            "scan_agent_processes": Mock(return_value=[process]),
            "_read_process_details": Mock(return_value=details),
        }
        with patch.dict(find_processes.__globals__, replacements):
            self.assertEqual(find_processes(), [])


class ProcessOutputTests(unittest.TestCase):
    def test_filter_and_deduplicate(self) -> None:
        output = """  PID TTY      COMM
 101 ttys001  claude
 101 ttys001  claude
 202 ??       claude bg-spare
 303 ??       claude bg-pty-ho
 404 ttys005  /opt/claude
 ??? ttys007  opencode
 505
"""
        processes = parse_ps_output(output, require_tty=True)
        self.assertEqual([(p.pid, p.agent) for p in processes], [(101, "claude"), (404, "claude")])
        self.assertFalse(processes[0].background)

    def test_optional_tty_filter(self) -> None:
        process = parse_ps_output("202 ?? claude bg-spare\n")[0]
        self.assertEqual(process.tty, "??")
        self.assertTrue(process.background)

    @patch("process_scan._has_claude_session", return_value=False)
    @patch("process_scan.subprocess.run")
    def test_unclaimed_spare_is_not_discovered(self, run_mock: Mock, _state_mock: Mock) -> None:
        run_mock.return_value = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout="61454 ttys015 claude bg-spare\n",
        )
        self.assertEqual(scan_agent_processes(require_tty=True), [])
        run_mock.assert_called_once()

    @patch("process_scan._has_claude_session", return_value=True)
    @patch("process_scan.subprocess.run")
    def test_claimed_spare_is_discovered(self, run_mock: Mock, _state_mock: Mock) -> None:
        run_mock.return_value = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout="61454 ttys015 claude bg-spare\n",
        )
        processes = scan_agent_processes(require_tty=True)
        self.assertEqual(len(processes), 1)
        self.assertEqual(processes[0].pid, 61454)
        self.assertEqual(processes[0].agent, "claude")
        self.assertTrue(processes[0].background)


class UserStoppedTests(unittest.TestCase):
    def test_explicit_stop_is_preserved(self) -> None:
        self.assertTrue(is_user_stopped({"tags": '{"user_stopped": true}'}))
        self.assertTrue(is_user_stopped({"tags": {"user_stopped": True}}))
        self.assertFalse(is_user_stopped({"tags": {"user_stopped": False}}))
        self.assertFalse(is_user_stopped({"tags": "invalid"}))
        self.assertFalse(is_user_stopped({"tags": None}))


if __name__ == "__main__":
    unittest.main()
