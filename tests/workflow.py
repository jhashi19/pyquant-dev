from pathlib import Path
from uuid import uuid4

import pytest

from helpers import send, terms
from pyquant import db, markets, worker
from pyquant.version import register_logic

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DAY = "2025-04-15"
KEYS = [markets.BASE, markets.CREDIT]


def at(time):
    return f"{DAY}T{time}:00+09:00"


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


class Workflow:
    def __init__(self, client, clock, seed):
        self.client, self.clock, self.seed = client, clock, seed
        self.workers = {}
        with db.session() as c:
            self.logic = register_logic(
                c,
                dict(
                    version="0.1.0",
                    git_sha="1" * 40,
                    dirty=False,
                    artifact_sha256="a" * 64,
                    lock_sha256="b" * 64,
                ),
            )
            for role in worker.KINDS:
                self.workers[role] = uuid4()
                worker.register(c, self.workers[role], role, self.logic)

    def time(self, clock):
        self.clock.write_text(at(clock))

    def post(self, path, data=None, status=200, **kwargs):
        return ok(send(self.client, path, data, **kwargs), status)

    def get(self, path):
        return ok(self.client.get("/api/v1" + path))

    def tick(self, role, complete=True):
        with db.session() as c:
            task = worker.claim(c, self.workers[role])
        assert task
        if complete:
            worker.process(task)
        return task

    def import_csv(self, content):
        resp = self.client.post(
            "/api/v1/imports",
            files={"file": ("synthetic.csv", content, "text/csv")},
            data={"market_date": DAY, "build_setting_id": self.seed["BUILD"]},
            headers={"X-Operation-Id": str(uuid4())},
        )
        path = "/imports/" + ok(resp, 202)["import_id"]
        self.tick("IMPORT")
        return self.get(path)

    def adopt(self, batch):
        return [
            self.post(
                "/quotes/" + r["quote_version_id"] + "/decisions",
                {"decision": "ADOPT", "reason": "入力確認"},
                201,
            )["decision_id"]
            for r in batch["rows"]
            if not r["issue"]
        ]

    def market(self, decisions):
        return self.post(
            "/markets",
            dict(
                market_date=DAY,
                scope="JPY_SYN",
                ref_id=self.seed["ref_id"],
                build_setting_id=self.seed["BUILD"],
                observation_cutoff=at("15:00"),
                fixing_cutoff=at("15:00"),
                decision_ids=decisions,
                reason="受入",
            ),
            201,
        )

    def build(self, m, keys=KEYS):
        path = "/markets/" + m["market_id"]
        self.post(
            path + "/builds",
            dict(expected_revision=m["revision"], component_keys=keys),
            202,
        )
        self.tick("BUILD")
        return self.get(path)

    def lock(self, m, time):
        path = "/markets/" + m["market_id"]
        m = self.build(m)
        assert m["state"] == "QA_PENDING", m["build_attempts"]
        q = self.post(path + "/qa", dict(expected_revision=m["revision"]), 201)
        assert q["passed"] and all(abs(x["residual"]) <= 1e-6 for x in q["checks"])
        self.time(time)
        return self.post(
            path + "/lock",
            dict(expected_revision=m["revision"], qa_id=q["qa_id"], reason="QA確認"),
        )

    def inputs(self, tid):
        return dict(
            valuation_date=DAY,
            trade_ids=[tid],
            trade_as_of=at("16:00"),
            trade_record_cutoff=at("16:00"),
            market=dict(mode="LATEST", scope="JPY_SYN"),
            market_cutoff=at("16:00"),
            fixing_cutoff=at("16:00"),
            ref_as_of=at("16:00"),
            pricing_setting_id=self.seed["PRICING"],
            execution_setting_id=self.seed["EXECUTION"],
        )


@pytest.fixture
def flow(client, database, seed):
    return Workflow(client, database, seed)


@pytest.fixture
def baseline(flow):
    f = flow
    f.clock.write_text("2025-04-10T10:00:00+09:00")
    t = f.post("/trades", terms(f.seed["ref_id"]), 201)
    path = "/trades/" + t["trade_id"] + "/versions/" + t["trade_version_id"]
    f.post(path + "/commit", dict(reason="A01", draft_token=t["draft_token"]))
    f.time("15:01")
    batch = f.import_csv((EXAMPLES / "market.csv").read_bytes())
    m = f.lock(f.market(f.adopt(batch)), "15:45")
    return t, batch, m
