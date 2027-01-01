import unittest
from unittest.mock import patch
from workflow.orchestrator import asset_production as ap


class Production(unittest.TestCase):
    def setUp(self):
        self.j = dict(memory_mb=100, budget=3, deadline_s=8, format="png", **{"class": "icon"})
        self.p = dict(id="one", host="cpu", runtime="x", revision="1", profile="small",
                      formats=["png"], local=True, available=True, fresh=True, qualified=True,
                      rights_ok=True, cost=0, seconds=3, memory_mb=50, **{"class": "icon"})
        self.i = dict(profiles=[self.p])
        self.pin = ap.plan(self.j, self.i)["pin"]
        self.event = dict(pin=self.pin, adapter="one", seconds=3, cost=0,
                          status="produced", sha256="d"*64)

    def test_denials(self):
        for field, value in dict(local=False, available=False, rights_ok=False, fresh=False,
                                 qualified=False, formats=["ogg"], cost=1, seconds=9,
                                 memory_mb=110).items():
            with self.subTest(field=field):
                self.assertEqual(ap.plan(self.j, dict(profiles=[dict(self.p, **{field:value})]))["state"],
                                 "blocked")
        self.assertEqual(ap.plan(dict(self.j, controls=["pose"]), self.i)["state"], "blocked")

    def test_review(self):
        self.assertEqual(ap.plan(self.j, self.i, [self.event])["state"], "awaiting_review")
        ok = dict(pin=self.pin, status="accepted", sha256=self.event["sha256"])
        self.assertEqual(ap.plan(self.j, self.i, [self.event,ok])["state"], "accepted_preview")
        with self.assertRaises(ValueError):
            ap.plan(self.j, self.i, [self.event, dict(ok, sha256="e"*64)])
        with self.assertRaises(ValueError):
            ap.plan(dict(self.j, budget=4), self.i, [self.event])

    def test_fallback(self):
        self.i["profiles"].extend(dict(self.p, id=name) for name in ("two","three"))
        self.i["failures"] = {ap.key(self.p):1}
        pin = ap.plan(self.j, self.i)["pin"]
        event = dict(self.event, pin=pin, status="oom")
        result = ap.plan(self.j, self.i, [event])
        self.assertEqual(result["failures"][ap.key(self.p)], 2)
        self.assertEqual(result["selected"], "three")
        again = ap.plan(self.j, self.i, [event, dict(event, adapter="three")])
        self.assertEqual(again["state"], "blocked")
        self.assertEqual(ap.plan(self.j, self.i, [dict(event, seconds=6)])["state"], "blocked")
        self.assertEqual(ap.plan(self.j, self.i, [dict(event, seconds=10)])["state"], "overrun")
        self.i["failures"] = result["failures"]
        self.assertEqual(ap.plan(self.j, self.i)["selected"], "three")
        self.p["revision"] = "2"
        self.assertEqual(ap.plan(self.j, self.i)["selected"], "one")

    def test_local_agent(self):
        j = dict(self.j, role="asset-planner", brief="Tag")
        self.i["agents"] = {"local":[]}
        self.assertEqual(ap.plan(j, self.i, config={})["state"], "blocked")
        self.i["agents"]["local"] = ["example"]
        with patch.object(ap, "select_model", return_value=dict(ok=True, qualification_status="qualified",
                          selected_runtime_name="example", local_offload={"eligible_task":True})) as route:
            with patch.object(ap, "load_merged_registry", return_value={}):
                self.assertEqual(ap.plan(j, self.i, config={})["state"], "blocked")
            self.assertFalse(route.call_args.kwargs["allow_local_offload"])

    def test_benchmark(self):
        rows = [dict(brief=str(i), policy_ok=True, memory_ok=True, control_s=10,
                     attempts=[dict(seed=j, total_s=3, accepted=i<8) for j in range(3)])
                for i in range(10)]
        self.assertTrue(ap.qualify(rows)["eligible_for_review"])
        rows[0]["attempts"][0]["accepted"] = False
        self.assertFalse(ap.qualify(rows)["eligible_for_review"])
        with self.assertRaises(ValueError):
            ap.qualify(rows[:1])
