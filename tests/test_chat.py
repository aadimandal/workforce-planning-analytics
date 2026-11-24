"""Chat with the planner: question parsing, answers from the real engine, follow-ups and downloads."""
import io
import os
import unittest
import warnings

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.main import app
from backend.chat.parser import parse

warnings.filterwarnings("ignore")
LOCS, ROLES = ["site_a", "site_b"], ["manager", "trainer"]


class ParserTest(unittest.TestCase):
    def check(self, message, intent, **expected):
        q = parse(message, LOCS, ROLES)
        self.assertEqual(q.intent, intent, message)
        for key, value in expected.items():
            self.assertEqual(getattr(q, key), value, (message, key))
        return q

    def test_everyday_questions(self):
        self.check("hi", "help")
        self.check("How many trainers do I need next week?", "staffing", role="trainer", days=7)
        self.check("how many people will I need on saturday", "staffing", weekday=5, days=1)
        self.check("Show me Monday's schedule", "schedule", weekday=0)
        self.check("where are the booking gaps this week", "gaps", days=7)
        self.check("how busy will site b be tomorrow?", "forecast", location="site_b", days=1)
        self.check("How much will the next 2 weeks cost?", "cost", days=14)
        self.check("compare typical vs a busy week", "compare", confidence=None)
        self.check("how accurate is the forecast", "accuracy")
        self.check("what are the busiest times next week", "peak")
        self.check("download the excel schedule", "download")
        self.check("staff for the weekend at site_a", "staffing", weekday=5, days=2, location="site_a")
        self.check("plan for a very busy week", "staffing", confidence="Conservative")
        self.check("What will 2026-05-02 look like?", "staffing", date="2026-05-02")

    def test_what_if(self):
        q = self.check("what if bookings go up 20%?", "staffing", demand_change_pct=20.0)
        self.assertIn("what-if", q.understood)
        self.check("what if demand drops 10 percent", "staffing", demand_change_pct=-10.0)
        self.check("each trainer can handle 5 athletes, how many trainers next week", "staffing", units_per_worker=5.0, role="trainer")

    def test_follow_up_keeps_context(self):
        first = parse("how many trainers do I need at site_a next week", LOCS, ROLES)
        follow = parse("and on friday?", LOCS, ROLES, first)
        self.assertEqual((follow.intent, follow.weekday, follow.location), ("staffing", 4, "site_a"))
        everywhere = parse("what about all sites?", LOCS, ROLES, follow)
        self.assertIsNone(everywhere.location)
        busy = parse("compare typical vs a busy week", LOCS, ROLES, first)
        self.assertIsNone(parse("how much will it cost", LOCS, ROLES, busy).confidence)


class ChatApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def ask(self, message, conversation=None, **extra):
        response = self.client.post("/api/chat", json={"message": message, "conversation_id": conversation, **extra})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_conversation_on_sample_data(self):
        intro = self.client.get("/api/chat/intro").json()
        self.assertIn("sample", intro["data"]["label"])
        plan_start = intro["data"]["plan_start_label"]

        staff = self.ask("How many staff do I need next week?")
        cid = staff["conversation_id"]
        self.assertIn(plan_start, staff["reply"])
        self.assertIn("Estimated labor", staff["reply"])
        self.assertEqual({b["type"] for b in staff["blocks"]}, {"bars", "table"})
        self.assertTrue(staff["download_url"])

        saturday = self.ask("what about saturday?", cid)
        self.assertIn("Sat", saturday["reply"])
        schedule = self.ask("show me that schedule", cid)
        self.assertEqual(schedule["blocks"][0]["type"], "timeline")
        self.assertTrue(all("start" in item for item in schedule["blocks"][0]["items"]))

        book = load_workbook(io.BytesIO(self.client.get(schedule["download_url"]).content))
        self.assertTrue(book.sheetnames)

        what_if = self.ask("what if bookings go up 20%?", cid)
        self.assertIn("Compared with the normal plan", what_if["reply"])
        self.assertIn("+", what_if["reply"].split("Compared with the normal plan")[1])

        compare = self.ask("compare typical vs a busy week", cid)
        levels = [row[0] for row in compare["blocks"][0]["rows"]]
        self.assertEqual(levels, ["Typical", "Cautious", "Conservative"])

        self.assertIn("off by", self.ask("how accurate is the forecast?", cid)["reply"])
        self.assertIn("quietest", self.ask("where are the gaps next week?", cid)["reply"])
        self.assertIn("four weeks", self.ask("how many staff on 2030-01-01", cid)["reply"])

    def test_bigger_ratio_needs_fewer_hours(self):
        normal = self.ask("how much will next week cost at site_a")
        relaxed = self.ask("each trainer can handle 8 athletes - how much will next week cost at site_a")
        self.assertIn("−", relaxed["reply"])
        self.assertNotEqual(normal["reply"], relaxed["reply"])

    def test_uses_the_managers_own_dataset_and_settings(self):
        from test_planning_engine_workflow import sample_demand
        workspace = self.client.post("/api/workspaces").json()["id"]
        data = sample_demand(days=35).to_csv(index=False).encode()
        dataset = self.client.post("/api/datasets", params={"workspace_id": workspace},
                                   files={"file": ("demand.csv", io.BytesIO(data), "text/csv")}).json()
        config = {"bucket_minutes": 30, "operating_hours": {str(d): "14:00-15:00" for d in range(7)},
                  "roles": [{"role_id": "coach", "hourly_cost": 20, "maximum_headcount": 5}],
                  "coverage_rules": [{"role_id": "coach", "type": "ratio", "demand_units_per_worker": 5}],
                  "shift_constraints": {"minimum_hours": 1, "maximum_hours": 2, "start_increment_minutes": 30}}
        config["backtest_settings"] = {"models": ["seasonal_median"], "training_days": 28, "folds": 1, "metric": "mae"}
        unauthorized = self.client.post("/api/chat", json={"message": "how many coaches?", "workspace_id": workspace,
                                          "revision": 0, "dataset_id": dataset["id"], "config": config})
        self.assertEqual(unauthorized.status_code, 409)
        active = self.client.post(f"/api/workspaces/{workspace}/activate", json={"dataset_id": dataset["id"], "config": config})
        self.assertEqual(active.status_code, 200, active.text)
        revision = active.json()["revision"]
        reply = self.ask("how many coaches do I need next week?", workspace_id=workspace, revision=revision,
                         dataset_id=dataset["id"], dataset_name="demand.csv", config=config)
        self.assertIn("your data (demand.csv)", reply["data"]["label"])
        self.assertEqual(reply["data"]["roles"], ["coach"])
        self.assertIn("coach", reply["reply"])
        missing_roles = self.client.post("/api/chat", json={"message": "hi", "dataset_id": dataset["id"], "workspace_id": workspace, "revision": revision, "config": {}})
        self.assertEqual(missing_roles.status_code, 422)

    def test_bad_requests(self):
        self.assertEqual(self.client.post("/api/chat", json={"message": "  "}).status_code, 422)
        self.assertEqual(self.client.post("/api/chat", json={"message": "hi", "dataset_id": "missing"}).status_code, 404)
        self.assertEqual(self.client.get("/api/chat/nothing/workbook").status_code, 404)


if __name__ == "__main__":
    unittest.main()
