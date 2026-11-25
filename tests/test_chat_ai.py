"""AI chat: the model chooses tools, the planning engine supplies every number."""
import json
import unittest
import warnings

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.chat.agent import run_agent
from backend.chat.providers import AnthropicProvider, OpenAICompatibleProvider, Provider
from backend.chat.router import DEMO_CONFIG, SAMPLE, build_router
from backend.chat.planner import Planner
from backend.chat.tools import TOOLS, run_tool

warnings.filterwarnings("ignore")
PLANNER = Planner(pd.read_csv(SAMPLE, parse_dates=["bucket_start"]), DEMO_CONFIG, "sample")


class ScriptedModel(Provider):
    """Plays back tool calls, then writes an answer from the tool results it received."""
    name, model = "scripted", "test"

    def __init__(self, calls, local=True):
        self.calls, self.local, self.seen = list(calls), local, []

    def complete(self, system, transcript, tools):
        self.seen.append(list(transcript))
        if self.calls:
            batch = self.calls.pop(0)
            return {"text": "", "tool_calls": [{"id": f"t{i}", "name": n, "args": a} for i, (n, a) in enumerate(batch)]}
        results = [json.loads(t["content"]) for t in transcript if t["role"] == "tool"]
        return {"text": "ANSWER " + json.dumps(results)[:4000], "tool_calls": []}


class ToolTest(unittest.TestCase):
    def test_every_tool_runs(self):
        for tool in TOOLS:
            result, blocks, _ = run_tool(PLANNER, tool["name"], {})
            self.assertNotIn("error", result, tool["name"])

    def test_staffing_tool_reads_plain_time_words(self):
        result, blocks, download = run_tool(PLANNER, "staffing_plan", {"when": "saturday", "location": "Site A", "role": "trainers"})
        self.assertEqual(result["period"]["days"], 1)
        self.assertEqual(pd.Timestamp(result["period"]["start"]).dayofweek, 5)
        self.assertIn("site_a", result["summary"])
        self.assertTrue(download)

    def test_history_tool_answers_past_questions(self):
        result, blocks, _ = run_tool(PLANNER, "booking_history", {"group_by": "weekday", "start_date": "2026-03-01", "end_date": "2026-03-31"})
        self.assertEqual(len(result["rows"]), 7)
        self.assertGreater(result["total_bookings"], 0)
        self.assertEqual(blocks[0]["type"], "bars")
        months, _, _ = run_tool(PLANNER, "booking_history", {"group_by": "month", "start_date": "2026-01-01"})
        self.assertEqual([r[0] for r in months["rows"]], ["Jan 2026", "Feb 2026", "Mar 2026", "Apr 2026"])

    def test_bad_arguments_become_messages_for_the_model(self):
        with self.assertRaises(ValueError) as error:
            run_tool(PLANNER, "staffing_plan", {"location": "Paris"})
        self.assertIn("site_a", str(error.exception))
        far, _, _ = run_tool(PLANNER, "staffing_plan", {"when": "2030-01-01"})
        self.assertIn("four weeks", far["error"] if "error" in far else far["summary"])


class AgentTest(unittest.TestCase):
    def test_multi_step_question_uses_engine_numbers(self):
        model = ScriptedModel([[("staffing_plan", {"when": "next week", "location": "site_a"}),
                                ("staffing_plan", {"when": "next week", "location": "site_b"})],
                               [("booking_history", {"group_by": "week"})]])
        reply = run_agent(model, PLANNER, [], "Which site needs more people next week, and is that normal?")
        self.assertEqual(reply.tools_used, ["staffing_plan", "staffing_plan", "booking_history"])
        self.assertIn("site_a", reply.text)
        self.assertIn("site_b", reply.text)
        self.assertTrue(reply.download)
        self.assertTrue(any(b["type"] == "bars" for b in reply.blocks))
        from backend.chat.agent import system_prompt
        self.assertIn("2026-04-27", system_prompt(PLANNER))

    def test_tool_errors_are_returned_to_the_model(self):
        model = ScriptedModel([[("staffing_plan", {"location": "Paris"})]])
        reply = run_agent(model, PLANNER, [], "staff in Paris?")
        self.assertIn("Unknown location", reply.text)

    def test_history_is_passed_back(self):
        model = ScriptedModel([])
        run_agent(model, PLANNER, [{"role": "user", "text": "hi"}, {"role": "assistant", "text": "hello"}], "and tomorrow?")
        self.assertEqual([t["role"] for t in model.seen[0]], ["user", "assistant", "user"])

    def test_multi_location_scope_does_not_allow_an_unrelated_metric(self):
        model = ScriptedModel([[("labor_cost", {"location": "site_a"})]])
        reply = run_agent(model, PLANNER, [], "How many bookings do you forecast for each location next week?")
        self.assertFalse(reply.model_routed)
        self.assertFalse(reply.tools_used or reply.run_id or reply.facts)
        self.assertIn("Choose one location", reply.text)


class ProviderFormatTest(unittest.TestCase):
    transcript = [{"role": "user", "text": "staff next week?"},
                  {"role": "assistant", "text": "", "tool_calls": [{"id": "a", "name": "staffing_plan", "args": {"when": "next week"}},
                                                                   {"id": "b", "name": "labor_cost", "args": {}}]},
                  {"role": "tool", "id": "a", "name": "staffing_plan", "content": "{}"},
                  {"role": "tool", "id": "b", "name": "labor_cost", "content": "{}"}]

    def test_anthropic_request_and_response(self):
        sent = {}

        class Response:
            def raise_for_status(self): pass
            def json(self): return {"content": [{"type": "text", "text": "Checking."},
                                                {"type": "tool_use", "id": "x", "name": "coverage_gaps", "input": {"when": "saturday"}}]}

        def post(url, headers, json, timeout):
            sent.update(json); return Response()

        out = AnthropicProvider("key", "claude-sonnet-5-5", post=post).complete("sys", self.transcript, TOOLS)
        self.assertEqual(out["tool_calls"], [{"id": "x", "name": "coverage_gaps", "args": {"when": "saturday"}}])
        messages = sent["messages"]
        self.assertEqual([m["role"] for m in messages], ["user", "assistant", "user"])
        self.assertEqual([c["tool_use_id"] for c in messages[2]["content"]], ["a", "b"])   # both results in one turn
        self.assertEqual(sent["system"], "sys")

    def test_openai_compatible_request_and_response(self):
        sent = {}

        class Response:
            def raise_for_status(self): pass
            def json(self): return {"choices": [{"message": {"content": None, "tool_calls": [
                {"id": "c1", "function": {"name": "demand_forecast", "arguments": '{"when": "tomorrow"}'}}]}}]}

        def post(url, headers, json, timeout):
            sent.update(json, url=url); return Response()

        provider = OpenAICompatibleProvider("http://localhost:11434/v1", "qwen2.5:7b", post=post)
        self.assertTrue(provider.local)
        out = provider.complete("sys", self.transcript, TOOLS)
        self.assertEqual(out["tool_calls"][0]["args"], {"when": "tomorrow"})
        self.assertEqual(sent["url"], "http://localhost:11434/v1/chat/completions")
        self.assertEqual([m["role"] for m in sent["messages"]], ["system", "user", "assistant", "tool", "tool"])
        self.assertFalse(OpenAICompatibleProvider("https://api.example.com/v1", "m").local)


class RouterAiTest(unittest.TestCase):
    def client(self, model):
        app = FastAPI()
        app.include_router(build_router(lambda _id: None, provider_factory=lambda: model))
        return TestClient(app)

    def test_ai_answer_with_blocks_download_and_memory(self):
        model = ScriptedModel([[("shift_schedule", {"when": "monday"})]])
        client = self.client(model)
        first = client.post("/api/chat", json={"message": "who's working monday?"}).json()
        self.assertEqual(first["engine"], "ai")
        self.assertNotIn("ANSWER", first["reply"])
        self.assertIn("shift line", first["reply"])
        self.assertTrue(first["run_id"])
        self.assertTrue(all(f["run_id"] == first["run_id"] for f in first["facts"]))
        self.assertEqual(first["blocks"][0]["type"], "timeline")
        self.assertEqual(client.get(first["download_url"]).status_code, 200)
        follow_up = client.post("/api/chat", json={"message": "And Saturday?", "conversation_id": first["conversation_id"]}).json()
        self.assertEqual([t["role"] for t in model.seen[-1]][:2], ["user", "assistant"])
        self.assertEqual(follow_up["scope"]["start"], "2026-05-02")
        self.assertEqual(follow_up["understood"], ["shift_schedule"])
        calls = len(model.seen)
        thanks = client.post("/api/chat", json={"message": "thanks", "conversation_id": first["conversation_id"]}).json()
        self.assertFalse(thanks["run_id"])
        self.assertEqual(len(model.seen), calls)

    def test_falls_back_to_rules_when_the_ai_fails(self):
        class Broken(Provider):
            local = True
            def complete(self, *args): raise ConnectionError("offline")
        reply = self.client(Broken()).post("/api/chat", json={"message": "how many staff next week"}).json()
        self.assertEqual(reply["engine"], "rules")
        self.assertIn("didn't respond", reply["reply"])
        self.assertIn("Estimated labor", reply["reply"])

    def test_legacy_online_provider_is_never_selected(self):
        model = ScriptedModel([], local=False)
        result = self.client(model).post("/api/chat", json={"message": "how many staff next week"}).json()
        self.assertFalse(model.seen)
        self.assertEqual(result["engine"], "rules")


if __name__ == "__main__":
    unittest.main()
