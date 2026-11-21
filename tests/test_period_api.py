"""Exercise the public versioned workflow using the normal workspace upload lifecycle."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
import unittest

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.main import app
from test_operating_periods import DAY, LUNCH, PREP, example, transactions


class OperationalAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.wid = self.client.post("/api/workspaces").json()["id"]
        self.base = "/api/operations/v1/workspaces/" + self.wid
        self.raw = example()
        self.dates = {"start":str(DAY), "end":str(DAY)}
        self.request = dict(revision=0, configuration=self.raw, **self.dates)

    def post(self, route, payload, status=200):
        r = self.client.post(self.base + route, json=payload)
        self.assertEqual(r.status_code, status, r.text[:3000])
        return r.json()

    def propose(self, revision=0):
        return self.post("/proposals", {**self.request, "revision":revision}, 201)

    def apply(self, proposal):
        return self.post("/proposals/" + proposal["id"] + "/apply", {"revision":proposal["revision"], "approved":True})

    def upload(self):
        start = DAY-timedelta(days=14)
        raw = transactions(start, 14).to_csv(index=False)
        r = self.client.post("/api/raw-datasets", params={"workspace_id":self.wid}, files={"file":("restaurant.csv",raw,"text/csv")})
        self.assertEqual(r.status_code, 200, r.text)
        uploaded = r.json()
        p = dict(revision=1, candidate_revision=uploaded["candidate_revision"], raw_id=uploaded["id"],
                 columns={"timestamp":"timestamp", "location":"location"},
                 complete_observations=[dict(location=l, start=str(start), end=str(DAY-timedelta(days=1))) for l in self.raw["locations"]])
        return p

    def test_discovery_validation_dry_run_approval_and_conflict(self):
        cap = self.client.get("/api/operations/v1/capabilities").json()
        self.assertFalse(cap["work_completion"]["supported"])
        self.assertIn("deadline_optimization", cap["unsupported"])
        self.assertIn("deadline", cap["work_completion"]["reserved_contract"]["properties"])
        self.raw["work_completion"] = {}
        self.post("/validate", self.request, 422)
        self.raw.pop("work_completion")
        term = self.raw["period_types"]["prep"]["policy"]["rules"]["lunch_prep"]["inputs"][0]["source"]
        term["selector"] = "nearest_lunch"
        self.assertEqual(self.post("/validate", self.request, 422)["detail"][0]["type"], "unsupported_selector")
        term.pop("selector")
        report = self.post("/validate", self.request)
        self.assertEqual(len(report["affected_periods"]), 5)
        self.assertEqual(self.client.get(self.base + "/configuration").json(), {"revision":0, "configuration":None})
        a, b = self.propose(), self.propose()
        self.post("/proposals/" + a["id"] + "/apply", {"revision":0, "approved":False}, 422)
        self.post("/proposals/" + a["id"] + "/apply", {"revision":0, "approved":1}, 422)
        def apply(p):
            return self.client.post(self.base+"/proposals/"+p["id"]+"/apply", json={"revision":0,"approved":True}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(apply, [a,b])), [200,409])
        self.assertEqual(self.client.get(self.base + "/configuration").json()["configuration"], self.raw)
        periods = self.client.get(self.base + "/periods", params={**self.dates, "revision":1}).json()
        self.assertEqual(periods["dependencies"][0]["sources"], [LUNCH])
        self.raw["locations"]["downtown"]["overrides"] = {"prep":{"roles":{"cook":{"core":2}}}}
        change = self.propose(1)
        self.assertEqual(change["affected_periods"], [PREP])

    def test_upload_forecast_plan_comparison_workbook_and_invalidation(self):
        self.apply(self.propose())
        p = self.upload()
        candidate = self.post("/prepare", p)
        active = self.post("/activate", dict(revision=1, candidate_revision=p["candidate_revision"], candidate_id=candidate["id"]))
        query = dict(revision=1, **self.dates, origin="forecast", **active, compare={"period_id":PREP, "role":"cook"},
                     workbook_measure="sandwich", destination_ids=[PREP, LUNCH])
        result = self.post("/preview", query)
        prep = [r for r in result["plan"]["coverage"] if r["period_id"] == PREP]
        self.assertEqual([r["required_headcount"] for r in prep], [2]*4)
        self.assertEqual(result["plan"]["status"], "covered")
        self.assertEqual(len(result["scorecard"]), 4)
        self.assertEqual(self.post("/preview", {**query, "forecast_through":str(DAY-timedelta(days=1))}, 422)["detail"]["code"],
                         "forecast_horizon")
        self.assertEqual(set(result["comparisons"]), {"flexible", "core_full_period", "everyone_full_period"})
        route = self.base + "/previews/" + result["id"] + "/workbook"
        book_resp = self.client.get(route, params={"scenario":"everyone_full_period"})
        self.assertEqual(book_resp.status_code, 200, book_resp.text[:150] if book_resp.status_code != 200 else "")
        book = load_workbook(BytesIO(book_resp.content), read_only=True)
        self.assertIn("Week of 2026-01-12", book.sheetnames)
        self.assertEqual(book["Workload trace"]["A2"].value, PREP)
        self.assertIn("point_prediction", next(book["Demand measures"].values))
        book.close()
        self.raw["roles"]["cook"]["hourly_cost"] = 25
        self.apply(self.propose(1))
        retained = self.post("/preview", {**query,"revision":2,"compare":None})
        self.assertGreater(retained["plan"]["labor_cost"], result["plan"]["labor_cost"])
        self.raw["product_groups"]["salad"]["values"] = ["green-salad"]
        self.apply(self.propose(2))
        self.post("/preview", {**query,"revision":3}, 409)
        self.post("/activate", dict(revision=3, candidate_revision=p["candidate_revision"], candidate_id=candidate["id"]), 409)

    def test_replacement_and_candidate_revisions(self):
        self.apply(self.propose())
        p = self.upload()
        proposed = {**self.request, "revision":1, "raw_id":p["raw_id"], "candidate_revision":p["candidate_revision"]}
        self.raw["product_groups"]["salad"]["column"] = "missing_column"
        self.assertEqual(self.post("/validate",proposed,422)["detail"]["code"],"unknown_column")
        self.raw["product_groups"]["salad"]["column"] = "product"
        bound = self.post("/proposals",proposed,201)
        candidate = self.post("/prepare", p)
        self.client.post("/api/workspaces/" + self.wid + "/invalidate-candidate")
        self.post("/proposals/"+bound["id"]+"/apply",dict(approved=True,revision=1),409)
        self.post("/activate",dict(revision=1, candidate_revision=p["candidate_revision"], candidate_id=candidate["id"]),409)
        p["candidate_revision"] += 1
        c = self.post("/prepare",p)
        active = self.post("/activate",dict(revision=1, candidate_revision=p["candidate_revision"],candidate_id=c["id"]))
        yesterday = DAY-timedelta(days=1)
        past = self.post("/preview", dict(revision=1, start=str(yesterday), end=str(yesterday), origin="historical",
                                         **active, destination_ids=[f"downtown/{yesterday}/prep"]))
        self.assertEqual(past["plan"]["trace"][0]["origin"],"historical")
        self.assertEqual(past["plan"]["labor_cost"],80)
        self.client.post("/api/workspaces/" + self.wid + "/replacement")
        self.post("/preview",dict(revision=1, **self.dates, origin="forecast", **active),409)
        self.post("/prepare",p,409)

    def test_hypothetical_trace_and_proposed_settings(self):
        proposal = self.propose()
        values = [dict(period_id=LUNCH, measure_id=m, bucket_start=f"{DAY}T{h:02d}:{minute:02d}:00",
                       prediction=(80 if m=="sandwich" else 40) if (h,minute)==(11,0) else 0)
                  for m in ("sandwich","salad") for h in (11,12,13) for minute in (0,30)]
        q = dict(revision=0, proposal_id=proposal["id"], **self.dates, destination_ids=[PREP], values=values)
        result = self.post("/preview", q)
        self.assertEqual(result["plan"]["labor_cost"], 80)
        self.assertEqual(result["plan"]["trace"][0]["origin"], "hypothetical")
        self.assertEqual(self.client.get(self.base+"/configuration").json()["revision"],0)
        err = self.post("/preview",{**q,"values":values[:-1]},422)
        self.assertEqual(err["detail"]["code"], "missing_forecast")
        self.assertEqual(self.post("/preview",{**q,"values":values + values[:1]},422)["detail"]["code"],"duplicate_bucket")
