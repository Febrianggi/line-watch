"""Streamlit app. Run: python -m streamlit run app.py"""
import altair as alt
import pandas as pd
import requests
import streamlit as st

import core, spc

try:
    ONLINE = st.secrets["n8n"]  # url and key of an n8n server that cannot reach api.py
except (KeyError, FileNotFoundError):
    ONLINE = None
WEBHOOK = ONLINE["url"] if ONLINE else "http://127.0.0.1:5678/webhook/line-watch"
INK, MUTED, ALARM = "#0b5c7a", "#5b6b73", "#c0361b"
KINDS = {"normal": "Normal", "geser": "Rata-rata bergeser 2 g", "drift": "Drift perlahan", "variasi": "Variasi melebar"}
num = lambda v, d=2: f"{v:.{d}f}".replace(".", ",")

st.set_page_config(page_title="Line Watch", layout="wide")
st.html("<style>[data-testid=stMain],[data-testid=stSidebarContent]{scrollbar-width:none!important}</style>")  # no side bar, the page still scrolls
core.seed()


def chart(a, col, title, limits):
    d = pd.DataFrame({"no": range(1, len(a["ts"]) + 1), "waktu": pd.to_datetime(a["ts"]), "nilai": a[col],
                      "aturan": [", ".join(r for r in f if (r == "R1") == (col == "range")) for f in a["rules"]]})
    d["status"] = d.aturan.where(d.aturan != "", "tidak ada")
    y = alt.Y("nilai:Q", title=title, scale=alt.Scale(zero=col == "range", padding=12 if col == "mean" else 0), axis=alt.Axis(grid=False, tickCount=5))
    x = alt.X("no:Q", title="Titik ke-" if col == "range" else None, scale=alt.Scale(domain=[0, len(d) + 9], nice=False), axis=alt.Axis(grid=False))
    tip = [alt.Tooltip("no", title="Titik"), alt.Tooltip("waktu:T", format="%d/%m/%Y %H:%M", title="Waktu"),
           alt.Tooltip("nilai", format=".2f", title=title), alt.Tooltip("status", title="Aturan terlanggar")]
    lim = pd.DataFrame([{"nama": f"{k} {num(v)}", "v": v, "garis": k, "x": len(d) + 1.6} for k, v in limits.items()])
    base = alt.Chart(d).encode(x=x, y=y)
    return alt.layer(
        alt.Chart(lim).mark_rule(color=MUTED, strokeWidth=1).encode(
            y="v:Q", strokeDash=alt.condition("datum.garis == 'CL'", alt.value([1, 0]), alt.value([5, 4]))),
        alt.Chart(lim).mark_text(align="left", dy=-7, color=MUTED, fontSize=12).encode(x="x:Q", y="v:Q", text="nama"),
        alt.Chart(pd.DataFrame({"x": [spc.BASELINE + .5]})).mark_rule(color=MUTED, strokeDash=[2, 3], opacity=.7).encode(x="x:Q"),
        base.mark_line(color=INK, strokeWidth=2),
        base.mark_circle(color=INK, size=36, opacity=1).encode(tooltip=tip),
        base.transform_filter("datum.aturan != ''").mark_point(
            shape="diamond", filled=True, color=ALARM, size=130, opacity=1, stroke="#fbfcfc", strokeWidth=1.5).encode(tooltip=tip),
    ).properties(height=250 if col == "mean" else 150).configure_view(strokeWidth=0).configure_axis(
        labelColor=MUTED, titleColor=MUTED, labelFontSize=12, titleFontSize=12, titleFontWeight="normal", domainColor="#c5d0d5", tickColor="#c5d0d5")


st.title("Line Watch")
st.write("Peta kendali untuk line pengisian dan sistem, dengan laporan dari AI agent.")

with st.sidebar:
    last = st.query_params.get("unit")  # keeps the chosen unit after a reload
    systems = st.radio("Sumber data", (False, True), index=int(last in core.SYSTEMS), format_func=lambda s: "Sistem (data kurs)" if s else "Line pengisian (simulasi)")
    units = list(core.SYSTEMS if systems else core.LINES)
    line = st.selectbox("Unit", units, index=units.index(last) if last in units else 0 if systems else 1, key=f"unit{systems}",
                        format_func=lambda u: f"{u} (kurs {core.SYSTEMS[u]})" if systems else f"Line {u}")
    st.query_params["unit"] = line
    name = f"Sistem {line}" if systems else f"Line {line}"
    st.subheader("Tambah data")
    if systems:
        if st.button("Maju satu bulan", width="stretch") and not core.add_sample(line):
            st.info("Data bulan terakhir sudah tampil.")
    else:
        kind = st.selectbox("Kondisi proses", KINDS, format_func=KINDS.get)
        if st.button("Tambah satu subgrup", width="stretch"):
            core.add_sample(line, kind)
    if st.button("Ulang dari data awal", width="stretch"):
        core.reset()
        st.rerun()


@st.fragment(run_every=10)
def monitor():
    a = core.load(line)
    rules = a["rules"][-1]
    if rules:
        st.error(f"**{name} di luar kendali.** " + "; ".join(f"{r}: {spc.RULES[r]}" for r in rules) + ".")
    else:
        st.success(f"**{name} terkendali** pada titik terakhir.")
    st.altair_chart(chart(a, "mean", "Perubahan (% per bulan)" if systems else "Rata-rata (gram)", {"UCL": a["ucl"], "CL": a["cl"], "LCL": a["lcl"]}), width="stretch")
    st.altair_chart(chart(a, "range", "Selisih (poin %)" if systems else "Rentang R (gram)", {"UCL": a["r_ucl"], "CL": a["rbar"]}), width="stretch")
    note = ("Sinyal ini perubahan kurs bulanan yang dipakai sebagai contoh sistem, bukan data mesin." if systems else
            f"Data simulasi. Cpk 10 subgrup terakhir {num(a['cpk'])} terhadap spesifikasi {core.LSL:.0f} sampai {core.USL:.0f} gram.")
    st.markdown(f":small[Batas dihitung dari {spc.BASELINE} titik pertama (kiri garis putus-putus). Belah ketupat merah: aturan "
                f"terlanggar. {note}]")
    with st.expander("Lihat sebagai tabel"):
        st.dataframe(pd.DataFrame({"Waktu": a["ts"], "Nilai": a["mean"], "Rentang": a["range"],
                                   "Aturan": [", ".join(r) for r in a["rules"]]})[::-1], hide_index=True)


@st.fragment(run_every=10)
def agent():
    st.subheader("Usulan tindakan")
    actions = core.rows("action", 5)
    if not actions:
        st.write("Belum ada usulan. Agent mengirim usulan saat alarm berbunyi.")
    for act in actions:
        with st.container(border=True):
            st.markdown(f"**Unit {act['line']}: {act['title']}**")
            st.write(act["reason"])
            if act["status"] == "menunggu":
                yes, no = st.columns(2)
                yes.button("Setujui", key=f"y{act['id']}", type="primary", width="stretch", on_click=core.decide, args=(act["id"], "disetujui"))
                no.button("Tolak", key=f"n{act['id']}", width="stretch", on_click=core.decide, args=(act["id"], "ditolak"))
            else:
                st.markdown(f":small[Sudah {act['status']}.]")
    st.subheader("Laporan agent")
    reports = core.rows("report", 8)
    if not reports:
        st.write("Belum ada laporan. " + ("Pilih unit yang punya alarm, lalu buat laporannya." if ONLINE else "Aktifkan workflow n8n, lalu tunggu satu menit."))
    for i, r in enumerate(reports):
        with st.expander(r["question"] or f"Alarm unit {r['line']} ({r['rules']})", expanded=i == 0):
            st.markdown(f":small[{r['ts'].replace('T', ' ')}]")
            st.write(r["text"])
            if r["unknown"]:
                st.warning(f"Angka ini tidak ada di data: {r['unknown']}. Periksa sebelum dipakai.")


def ask(question, alarm=None):
    """Send a question to n8n. Online, the data travels with it and the answer is stored here; locally, n8n does both."""
    if not ONLINE:
        requests.post(WEBHOOK, json={"question": question}, timeout=90).raise_for_status()
        return
    data = {u: {**(s := core.summary(u)), "sop": {r: core.sop(u, r) for r in s["aturan_terakhir"]}}
            for u in ([alarm["line"]] if alarm else core.UNITS)}
    r = requests.post(WEBHOOK, json={"question": question, "data": data}, headers={"x-line-watch-key": ONLINE["key"]}, timeout=90)
    r.raise_for_status()
    text, _, proposal = r.json()["output"].partition("USULAN:")
    if alarm:
        core.add_report(text.strip(), alarm["line"], None, alarm["rules"], alarm["sample_id"])
        if proposal.strip():
            core.add_action(alarm["line"], proposal.strip(), f"Aturan terlanggar: {alarm['rules']}. Alasan lengkap ada di laporan agent.")
    else:
        core.add_report(text.strip(), None, question)


def try_ask(*args):
    with st.spinner("Agent sedang membaca data"):
        try:
            ask(*args)
        except (requests.RequestException, KeyError):
            st.error("Agent belum bisa dihubungi. Pastikan n8n berjalan, workflow aktif, dan API key terpasang.")


left, right = st.columns([3, 2], gap="large")
with left:
    monitor()
with right:
    st.subheader("Tanya agent")
    with st.form("tanya", border=False, clear_on_submit=True):
        q = st.text_input("Pertanyaan", placeholder="Unit mana yang paling perlu dicek?")
        sent = st.form_submit_button("Kirim")
    if sent and q.strip():
        try_ask(q)
    if ONLINE and (waiting := core.alerts()):
        st.write("Alarm menunggu laporan: " + ", ".join(f"unit {a['line']}" for a in waiting) + ".")
        mine = next((a for a in waiting if a["line"] == line), None)
        if not mine:
            st.write(f"{name} tidak punya alarm yang menunggu. Pilih unit lain di panel kiri.")
        elif st.button(f"Buat laporan {name}", type="primary"):
            try_ask(mine["prompt"], mine)
            st.rerun()
    agent()
