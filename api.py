"""HTTP API that n8n calls. Run: python -m uvicorn api:app --port 8000"""
import time
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

import core

core.seed()
app = FastAPI(title="Line Watch")
Line = Literal[core.UNITS]
Rule = Literal["WE1", "WE2", "WE3", "WE4", "R1"]


class Report(BaseModel):
    text: str
    line: Line | None = None
    question: str | None = None
    rules: str | None = None
    sample_id: int | None = None


class Action(BaseModel):
    line: Line
    title: str
    reason: str


claimed = {}  # (line, sample_id) -> time handed to n8n


@app.get("/alerts")
def alerts():
    """At most one new alarm per call, so a failed agent run never loses the report of another unit.
    The alarm is held for 5 minutes so a slow run is not started twice."""
    # ponytail: in-memory hold, fine for one API process; move it to the database when there are several
    fresh = [a for a in core.alerts() if time.time() - claimed.get((a["line"], a["sample_id"]), 0) > 300][:1]
    claimed.update({(a["line"], a["sample_id"]): time.time() for a in fresh})
    return fresh


@app.get("/line/{line}")
def line(line: Line):
    return core.summary(line)


@app.get("/sop/{line}/{rule}")
def sop(line: Line, rule: Rule):
    return {"aturan": rule, "arti": core.spc.RULES[rule], "tindakan": core.sop(line, rule)}


@app.post("/reports")
def report(r: Report):
    return core.add_report(r.text, r.line, r.question, r.rules or "", r.sample_id)


@app.post("/actions")
def action(a: Action):
    return core.add_action(a.line, a.title, a.reason)
