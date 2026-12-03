"""会话列表卡片的纯合成数据测试，不读取真实会话目录。"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lark_card import session_list_card


class SessionListCardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_dir = tempfile.TemporaryDirectory()
        self._home_patch = patch.dict(os.environ, {"HOME": self._temp_dir.name})
        self._home_patch.start()

    def tearDown(self) -> None:
        self._home_patch.stop()
        self._temp_dir.cleanup()

    def test_background_name_and_stopped_filter(self) -> None:
        state_dir = Path(self._temp_dir.name) / ".claude" / "sessions"
        state_dir.mkdir(parents=True)
        (state_dir / "61454.json").write_text(
            json.dumps({"sessionId": "synthetic", "name": "watchdog-binary-flip-fix"}),
            encoding="utf-8",
        )
        background = {
            "id": "background-session", "pid": 61454, "cwd": "/Users/dp/repo",
            "session_type": "terminal", "agent": "claude", "status": "idle",
        }
        helper = {
            "id": "auxiliary-stopped", "pid": 7750, "cwd": "/synthetic",
            "session_type": "standalone", "agent": "claude", "status": "stopped",
        }
        card = json.loads(session_list_card([background, helper]))
        text = json.dumps(card, ensure_ascii=False)
        self.assertIn("watchdog-binary-flip-fix", text)
        self.assertNotIn("auxiliary-stopped", text)
        self.assertIn("1 sessions", card["header"]["title"]["content"])


if __name__ == "__main__":
    unittest.main()
