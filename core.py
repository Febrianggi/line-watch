"""Storage and rules shared by the API (for n8n) and the Streamlit app."""
from copy import deepcopy
import json, re, sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

import spc

DB = Path(__file__).with_name("line_watch.db")
LINES = ("A", "B", "C")
TARGET, SIGMA, LSL, USL = 400.0, 1.5, 394.0, 406.0  # simulated filling weight in grams, assumed spec
STEP = timedelta(minutes=30)

# Exchange rates standing in for system signals: each currency plays one system, read once a month.
RATES = json.loads(Path(__file__).with_name("data").joinpath("currency_wars.json").read_text(encoding="utf-8"))
SYSTEMS = {f"S{i}": code for i, code in enumerate(RATES["rates"], 1)}
UNITS = (*LINES, *SYSTEMS)
SYSTEM_START = 60  # months loaded at the start; the rest is replayed one by one

# Generic reaction plan written for this demo. Replace with the plant's own OCAP documents.
SOP = {
    "WE1": "Tahan produk sejak subgrup terakhir yang normal. Timbang ulang 5 sampel. Cek timbangan dan nozzle pengisi.",
    "WE2": "Ambil satu subgrup tambahan sekarang. Bila masih melewati 2 sigma, panggil teknisi pengisian.",
    "WE3": "Cek setelan pengisi dan densitas bubuk batch terakhir. Naikkan frekuensi sampling jadi tiap 15 menit.",
    "WE4": "Rata-rata proses bergeser. Cek pergantian batch, shift, atau setelan. Setel ulang ke target bila terbukti bergeser.",
    "R1": "Variasi dalam subgrup naik. Cek kebocoran seal, nozzle tersumbat, dan getaran timbangan sebelum menyetel rata-rata.",
}

SOP_SYSTEM = {
    "WE1": "Cocokkan waktu lonjakan dengan log perubahan sistem. Pastikan datanya benar sebelum mencari penyebab lain.",
    "WE2": "Periksa pembacaan berikutnya lebih awal dari jadwal. Bila tetap tinggi, buka tiket pemeriksaan.",
    "WE3": "Bandingkan dengan sistem lain pada periode yang sama untuk melihat apakah pergeserannya terjadi bersama.",
    "WE4": "Tingkat dasar sistem mungkin sudah berubah. Tinjau apakah batas kendali perlu dihitung ulang.",
    "R1": "Perubahan antar pembacaan melebar. Cek pembacaan yang hilang, ganda, atau salah satuan.",
}


def system_signal(unit):
    """Monthly percent change. The rates themselves drift, so limits on their level would alarm nearly every month."""
    v = np.array(RATES["rates"][SYSTEMS[unit]])
    return RATES["dates"][1:], np.diff(np.log(v)) * 100


def sop(unit, rule):
    return (SOP_SYSTEM if unit in SYSTEMS else SOP)[rule]


@contextmanager
def db():
    con = sqlite3.connect(DB, timeout=10)
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE IF NOT EXISTS sample(id INTEGER PRIMARY KEY AUTOINCREMENT, line TEXT, ts TEXT, x TEXT);
        CREATE INDEX IF NOT EXISTS sample_line_id ON sample(line, id);
        CREATE TABLE IF NOT EXISTS report(id INTEGER PRIMARY KEY, ts TEXT, line TEXT, question TEXT, text TEXT,
                                          rules TEXT, sample_id INTEGER, unknown TEXT);
        CREATE TABLE IF NOT EXISTS action(id INTEGER PRIMARY KEY, ts TEXT, line TEXT, title TEXT, reason TEXT,
                                          status TEXT DEFAULT 'menunggu');""")
    try:
        with con:
            yield con
    finally:
        con.close()


def now():
    return datetime.now().isoformat(timespec="seconds")


def draw(rng, kind="normal", step=1):
    """One simulated subgroup. kind: normal, geser (mean shift), drift (grows with step), variasi (more spread)."""
    shift = {"geser": 2.0, "drift": 0.25 * step}.get(kind, 0.0)
    return np.round(rng.normal(TARGET + shift, SIGMA * (2.5 if kind == "variasi" else 1), spc.N), 2).tolist()


def seed(n=60, seed_value=42):
    """Fill an empty database: A stays normal, B drifts over the last 12 subgroups, C gets a wide last subgroup."""
    rng, start = np.random.default_rng(seed_value), datetime.now().replace(second=0, microsecond=0) - n * STEP
    with db() as con:
        have = {r["line"] for r in con.execute("SELECT DISTINCT line FROM sample")}
        for unit in set(SYSTEMS) - have:
            con.executemany("INSERT INTO sample(line, ts, x) VALUES(?,?,?)",
                            [(unit, t, json.dumps([v])) for t, v in list(zip(*system_signal(unit)))[:SYSTEM_START]])
        for line in LINES:
            if line in have:
                continue
            for i in range(n):
                kind = "drift" if line == "B" and i >= n - 12 else "variasi" if line == "C" and i == n - 1 else "normal"
                con.execute("INSERT INTO sample(line, ts, x) VALUES(?,?,?)",
                            (line, (start + (i + 1) * STEP).isoformat(), json.dumps(draw(rng, kind, i - n + 13))))


def reset():
    with db() as con:
        for t in ("sample", "report", "action"):
            con.execute(f"DELETE FROM {t}")
    seed()


def add_sample(line, kind="normal"):
    """Add a simulated subgroup, or the next real month for a system. False when a system has no months left."""
    with db() as con:
        if line in SYSTEMS:
            n = con.execute("SELECT COUNT(*) FROM sample WHERE line=?", (line,)).fetchone()[0]
            dates, signal = system_signal(line)
            if n < len(dates):
                con.execute("INSERT INTO sample(line, ts, x) VALUES(?,?,?)", (line, dates[n], json.dumps([signal[n]])))
            return n < len(dates)
        rows = con.execute("SELECT ts FROM sample WHERE line=? ORDER BY id", (line,)).fetchall()
        ts = datetime.fromisoformat(rows[-1]["ts"]) + STEP
        con.execute("INSERT INTO sample(line, ts, x) VALUES(?,?,?)",
                    (line, ts.isoformat(), json.dumps(draw(np.random.default_rng(), kind, 6))))
        return True


_loaded = {}  # (database, unit) -> (version, analysis)


def load(line):
    """Analysis of one unit. Samples are only added or cleared and ids are never reused, so an unchanged count and last id mean unchanged data."""
    key = str(DB), line
    with db() as con:
        version = tuple(con.execute("SELECT COUNT(*), MAX(id) FROM sample WHERE line=?", (line,)).fetchone())
        if key in _loaded and _loaded[key][0] == version:
            return deepcopy(_loaded[key][1])
        rows = con.execute("SELECT * FROM sample WHERE line=? ORDER BY id", (line,)).fetchall()
    a = spc.analyze([json.loads(r["x"]) for r in rows], *((LSL, USL) if line in LINES else ()))
    a = {**a, "id": [r["id"] for r in rows], "ts": [r["ts"] for r in rows]}
    _loaded[key] = version, a
    return deepcopy(a)


def summary(line, n=15):
    """Rounded facts for the agent."""
    a = load(line)
    r2 = lambda v: None if v is None or np.isnan(v) else round(float(v), 2)
    about = {"satuan": "gram", "target": TARGET, "spek": [LSL, USL], "cpk": r2(a["cpk"])} if line in LINES else {
        "satuan": "persen perubahan per bulan", "sumber": f"kurs {SYSTEMS[line]} per SDR, dipakai sebagai contoh sinyal sistem"}
    return {
        "line": line, **about,
        "garis_tengah": r2(a["cl"]), "ucl": r2(a["ucl"]), "lcl": r2(a["lcl"]), "ucl_R": r2(a["r_ucl"]),
        "status": "di luar kendali" if a["rules"][-1] else "terkendali",
        "aturan_terakhir": {r: spc.RULES[r] for r in a["rules"][-1]},
        "titik": [{"waktu": t[:16], "rata": r2(m), "R": r2(g), "aturan": f}
                  for t, m, g, f in zip(a["ts"][-n:], a["mean"][-n:], a["range"][-n:], a["rules"][-n:])],
    }


def alerts():
    """Lines whose latest subgroup breaks a rule. An ongoing episode is reported again only when a new rule appears."""
    out = []
    for line in UNITS:
        a = load(line)
        rules = a["rules"][-1]
        if not rules:
            continue
        with db() as con:
            last = con.execute("SELECT rules, sample_id FROM report WHERE line=? AND sample_id IS NOT NULL "
                               "ORDER BY id DESC LIMIT 1", (line,)).fetchone()
        if last:
            since = [f for i, f in zip(a["id"], a["rules"]) if i >= last["sample_id"]]
            if all(since) and set(rules) <= set(last["rules"].split(",")):
                continue
        out.append({"line": line, "rules": ",".join(rules), "sample_id": a["id"][-1],
                    "prompt": f"Alarm di unit {line}: " + "; ".join(f"{r} ({spc.RULES[r]})" for r in rules)
                              + ". Periksa datanya, baca SOP, lalu tulis laporan singkat dan usulkan satu tindakan."})
    return out


def unknown_numbers(text, line=None):
    """Decimal numbers in the agent's text that do not appear in the data it was given."""
    facts = json.dumps([summary(l, 60) for l in ([line] if line in UNITS else UNITS)])
    known = [float(v) for v in re.findall(r"\d+\.\d+", facts)]
    found = re.findall(r"\d+[.,]\d+", text)
    return [f for f in found
            if not any(round(k, len(re.split("[.,]", f)[1])) == float(f.replace(",", ".")) for k in known)]


def add_report(text, line=None, question=None, rules="", sample_id=None):
    bad = unknown_numbers(text, line)
    with db() as con:
        con.execute("INSERT INTO report(ts, line, question, text, rules, sample_id, unknown) VALUES(?,?,?,?,?,?,?)",
                    (now(), line, question, text, rules, sample_id, ", ".join(bad)))
    return {"jawaban": text, "angka_tak_dikenal": bad}


def add_action(line, title, reason):
    """The agent can only create a proposal. A person approves or rejects it in the app."""
    with db() as con:
        dup = con.execute("SELECT 1 FROM action WHERE line=? AND status='menunggu'", (line,)).fetchone()
        if dup:
            return {"hasil": f"Sudah ada usulan yang menunggu persetujuan untuk unit {line}."}
        con.execute("INSERT INTO action(ts, line, title, reason) VALUES(?,?,?,?)", (now(), line, title, reason))
    return {"hasil": "Usulan disimpan dan menunggu persetujuan supervisor."}


def decide(action_id, status):
    with db() as con:
        con.execute("UPDATE action SET status=? WHERE id=? AND status='menunggu'", (status, action_id))


def rows(table, n=20):
    assert table in ("report", "action")
    with db() as con:
        return [dict(r) for r in con.execute(f"SELECT * FROM {table} ORDER BY id DESC LIMIT ?", (n,))]
