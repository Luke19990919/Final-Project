"""One microphone per page, whatever the spec asks for (chat_home > voice_input > ai_result), and the kpi/chart demo_label."""
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#CFE9EA", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "12px"}
FORM = {"type": "form", "collection": "items", "submit_label": "存", "success_message": "ok", "fields": [{"name": "a", "label": "甲", "type": "text"}, {"name": "b", "label": "乙", "type": "text"}]}
CASES = {
    "chat_ai_voice": ([{"type": "chat_home", "voice": True, "fields": []}, {"type": "ai_result", "chat": True, "voice": {"auto_send": True}, "replies": [{"keywords": ["你好"], "text": "哈囉"}]}], ["chat-mic"]),
    "chat_vi_ai": ([{"type": "chat_home", "voice": True}, {"type": "voice_input", "target": "a"}, {"type": "ai_result", "voice": True}, FORM], ["chat-mic"]),
    "vi_ai": ([{"type": "voice_input", "target": "a"}, {"type": "ai_result", "voice": True}, FORM], ["voice-btn"]),
    "two_vi": ([{"type": "voice_input", "target": "a"}, {"type": "voice_input", "target": "b"}, FORM], ["voice-btn"]),
    "ai_only": ([{"type": "ai_result", "voice": True}], ["ai-voice-btn"]),
    "none": ([{"type": "ai_result"}], []),
}


def spec(comps):
    return {"app_name": "測試", "chosen_style": {"tokens": TOK}, "layout": {"archetype": "catalog", "nav": "top", "variants": {}}, "data_model": {"items": {"rows": [{"id": 1, "a": "x", "b": 3}]}},
            "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [{"type": "navbar"}] + comps}]}


class OneMic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); cls.store = VersionStore(Path(cls.tmp.name)); cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        for k, (comps, _) in CASES.items():
            assert agent.build_poc(spec(comps), project_id=k, store=cls.store, serve=False)["status"] == "success", k
        extra = [{"type": "kpi", "demo_label": "示範資料", "items": [{"label": "筆數", "collection": "items", "agg": "count"}]}, {"type": "chart", "kind": "bar", "title": "圖", "collection": "items", "group_by": "a", "demo_label": "示範資料"},
                 {"type": "kpi", "items": [{"label": "筆數", "collection": "items", "agg": "count"}]}]
        assert agent.build_poc(spec(extra), project_id="demo", store=cls.store, serve=False)["status"] == "success"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def mics(self, pid):
        steps = [{"action": "goto", "value": "#/?drawer=closed"}, {"action": "wait", "value": "300"}]
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{pid}/v1/", steps, Path(self.tmp.name) / pid, step_timeout_ms=5000)
        self.assertEqual(r["console_errors"], [])
        return r

    def test_exactly_the_highest_priority_mic_is_drawn(self):
        for k, (_, want) in CASES.items():
            with self.subTest(k):
                steps = [{"action": "goto", "value": "#/?drawer=closed"}, {"action": "wait", "value": "300"}] + [{"action": "assert_visible", "selector": f"[data-testid={t}]"} for t in want]
                r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{k}/v1/", steps, Path(self.tmp.name) / k, step_timeout_ms=5000)
                self.assertEqual([s["error"] for s in r["steps"] if not s["ok"]], [])
                n = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{k}/v1/", [{"action": "goto", "value": "#/?drawer=closed"}, {"action": "wait", "value": "300"},
                                                                                       {"action": "assert_count", "selector": "[data-testid=voice-btn], [data-testid=chat-mic], [data-testid=ai-voice-btn]", "value": str(len(want))}], Path(self.tmp.name) / (k + "n"), step_timeout_ms=5000)
                self.assertEqual([x["error"] for x in n["steps"] if not x["ok"]], [], k)

    def test_demo_label_shows_where_given_and_only_there(self):
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/demo/v1/", [{"action": "goto", "value": "#/?drawer=closed"}, {"action": "wait", "value": "300"}, {"action": "assert_count", "selector": "[data-testid=demo-label]", "value": "2"}], Path(self.tmp.name) / "d", step_timeout_ms=5000)
        self.assertEqual([x["error"] for x in r["steps"] if not x["ok"]], [])           # exactly 2: one kpi + one chart carry it, the second kpi did not ask
        self.assertIn("示範資料", r["steps"][-1]["visible_text"])


if __name__ == "__main__":
    unittest.main()
