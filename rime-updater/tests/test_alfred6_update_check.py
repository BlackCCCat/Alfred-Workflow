import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


UI_SCRIPTS = Path(__file__).resolve().parents[1] / "alfred6" / "wanxiang.alfredui" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(UI_SCRIPTS))

import bridge
import ui_check
from wanxiang import Asset


def asset(component):
    return Asset(component, "v2.0.0", component, f"{component}.zip", "https://example.invalid/file", 10, "2026-01-01T00:00:00Z")


class Alfred6UpdateCheckTests(unittest.TestCase):
    def test_check_reuses_release_list_and_uses_all_update_predicate(self):
        releases = [{"tag_name": "v2.0.0"}]
        with patch.object(ui_check.RimeConfig, "source", return_value="github"):
            with patch.object(ui_check, "list_releases", return_value=releases) as listing:
                with patch.object(ui_check, "latest_asset", side_effect=lambda component, **_kwargs: asset(component)) as latest:
                    with patch.object(ui_check, "asset_needs_update", side_effect=lambda item: item.component != "dict"):
                        updates, errors = ui_check.check_updates()
        listing.assert_called_once_with(include_model=False)
        self.assertEqual(latest.call_count, 3)
        self.assertTrue(all(call.kwargs["releases"] is releases for call in latest.call_args_list))
        self.assertEqual([item["component"] for item in updates], ["scheme", "model"])
        self.assertEqual(errors, {})

    def test_check_summary_shows_only_components_needing_update(self):
        state = {"status": "completed", "updates": [{"component": "scheme", "tag": "v2", "name": "scheme.zip"}, {"component": "model", "tag": "model", "name": "model.gram"}], "errors": {}}
        summary = ui_check.render_check(state)
        self.assertIn("方案：v2", summary)
        self.assertIn("模型：model", summary)
        self.assertNotIn("词库", summary)
        self.assertEqual(ui_check.render_check({"status": "completed", "updates": [], "errors": {}}), "当前已是最新。")

    def test_obsolete_check_cannot_overwrite_newer_check(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(ui_check, "CHECK_STATE_FILE", Path(directory) / "check.json"), patch.object(ui_check, "CHECK_LOCK_FILE", Path(directory) / "check.lock"):
                ui_check.write_check_state({"id": "new", "status": "checking"})
                with patch.object(ui_check, "check_updates", return_value=([{"component": "scheme"}], {})):
                    ui_check.run_check("old")
                self.assertEqual(ui_check.read_check_state(), {"id": "new", "status": "checking"})

    def test_check_process_start_failure_is_shown(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(ui_check, "CHECK_STATE_FILE", Path(directory) / "check.json"), patch.object(ui_check, "CHECK_LOCK_FILE", Path(directory) / "check.lock"):
                with patch.object(ui_check.subprocess, "Popen", side_effect=OSError("进程不可用")):
                    ui_check.start_check()
                state = ui_check.read_check_state()
                self.assertEqual(state["status"], "completed")
                self.assertIn("进程不可用", ui_check.render_check(state))

    def test_old_scheme_notes_do_not_override_new_open_check(self):
        check = {"status": "completed", "display_task_id": "", "updates": [{"component": "dict", "tag": "v2", "name": "dict.zip"}], "errors": {}}
        with patch.object(bridge, "task_ids", return_value=["old"]), patch.object(bridge, "read_state", return_value={"status": "completed", "scheme_notes": "旧方案说明"}):
            with patch.object(bridge, "read_check_state", return_value=check), patch.object(bridge, "record_text", return_value="本地记录"):
                with patch.object(bridge, "read_log", return_value="旧日志"):
                    self.assertIn("词库：v2", bridge.snapshot()["update"]["ids"]["notes_area"]["text"])
                    check["display_task_id"] = "old"
                    self.assertEqual(bridge.snapshot()["update"]["ids"]["notes_area"]["text"], "旧方案说明")

    def test_check_keeps_pulse_running_until_result_arrives(self):
        check = {"status": "checking", "started_at": ui_check.time.time(), "display_task_id": ""}
        with patch.object(bridge, "task_ids", return_value=[]), patch.object(bridge, "read_check_state", return_value=check):
            with patch.object(bridge, "record_text", return_value="本地记录"):
                self.assertEqual(bridge.snapshot()["pulse"]["interval"], 1)
                check.update(status="completed", updates=[], errors={})
                self.assertEqual(bridge.snapshot()["pulse"]["interval"], 0)

    def test_open_starts_check_and_completed_task_without_notes_rechecks(self):
        payload = {"update": {"ids": {name: {} for name in ("engine_picker", "source_picker", "schema_picker", "accelerator_picker")}}}
        with patch.object(bridge, "active_task", return_value=""), patch.object(bridge, "start_check") as start:
            with patch.object(bridge, "snapshot", return_value=payload), patch.object(sys, "argv", ["bridge.py", "open"]):
                with contextlib.redirect_stdout(io.StringIO()):
                    bridge.main()
        start.assert_called_once_with()

        check = {"display_task_id": "task", "after_task_id": ""}
        with patch.object(bridge, "read_state", return_value={"status": "completed"}), patch.object(bridge, "read_check_state", return_value=check):
            with patch.object(bridge, "start_check") as start, patch.object(bridge, "snapshot", return_value=payload):
                with patch.object(sys, "argv", ["bridge.py", "poll", "task"]), contextlib.redirect_stdout(io.StringIO()):
                    bridge.main()
        start.assert_called_once_with(display_task_id="task", after_task_id="task")


if __name__ == "__main__":
    unittest.main()
