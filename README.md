# Process Monitoring with Control Charts and an AI Agent

[English](README.md) | [Indonesian](README.id.md)

A small system for one recurring task: checking process data, deciding whether an alarm matters, and writing it up. Python calculates the control chart. An n8n agent reads the result, looks up the reaction plan, writes a short report, and proposes one action. A person approves or rejects the action in Streamlit. It covers two kinds of units: three simulated filling lines, and six systems whose signal is real exchange-rate data used as a stand-in.

## Key findings

Average number of subgroups until the first alarm, from 4,000 simulated runs per row (`python -m unittest`):

| Rules in use | Process is stable | Mean has shifted by 1 sigma of the subgroup mean |
|---|---|---|
| One point beyond 3 sigma | 368.8 (theory 370.4) | 42.8 (theory 43.9) |
| All four Western Electric rules | 90.0 (theory 91.75) | 9.3 (theory 9.22) |

- Using all four rules finds the shift about 4.6 times sooner, and gives about 4 times as many false alarms. With one subgroup every 30 minutes, a stable line running around the clock would raise a false alarm about every two days.
- For exchange-rate data the choice of signal matters more than the rules. Limits on the rate itself raise an alarm in 250 of 258 months, because rates drift. Limits on the monthly percent change raise one in 9 of 252.
- To avoid repeated messages, the agent reports an ongoing episode once, and again only when a new rule is broken.

Theory values: Champ and Woodall (1987), *Exact Results for Shewhart Control Charts with Supplementary Runs Rules*, Technometrics 29(4).

## How it works

```
Streamlit (app.py) ── question ──> n8n webhook ─┐
                                                ├─> Agent kualitas ──> POST /reports ──> Laporan agent
n8n, every minute ──> GET /alerts ──────────────┘        │
                                                         ├─ data_unit         GET  /line/{unit}
                                                         ├─ baca_sop          GET  /sop/{unit}/{rule}
                                                         └─ usulkan_tindakan  POST /actions ──> Usulan tindakan
```

- **The model does not calculate.** Limits, rules, and Cpk come from `spc.py`.
- **The agent cannot approve.** Its only write tool creates a proposal with status `menunggu`.
- **Numbers are checked.** Decimal numbers in a report that are not in the data are listed in a warning.

## How to read the app

The interface is in Indonesian.

| Label | Meaning |
|---|---|
| Sumber data | **Line pengisian (simulasi)** or **Sistem (data kurs)** |
| Unit | Line A to C, or system S1 to S6 |
| Rata-rata (gram) | X-bar chart: mean of five weights per subgroup |
| Rentang R (gram) | R chart: spread within a subgroup |
| Perubahan (% per bulan) | Individuals chart for a system: monthly percent change |
| Selisih (poin %) | Moving range: gap between two consecutive months |
| Red diamond | A rule is broken at that point (hover to see which) |
| Tanya agent | Send a question to the agent |
| Usulan tindakan | Proposals, with **Setujui** (approve) and **Tolak** (reject) |
| Laporan agent | Reports written by the agent |
| Tambah data | **Tambah satu subgrup** (simulated), **Maju satu bulan** (next real month), or **Ulang dari data awal** |

The starting data hold one stable line (A), one drifting line (B), and one line with a wide last subgroup (C). Systems start in April 2026 and can be replayed to November 2026.

| System | S1 | S2 | S3 | S4 | S5 | S6 |
|---|---|---|---|---|---|---|
| Rate used as signal | IDR | MYR | SGD | INR | KRW | JPY |

The first **Maju satu bulan** on S1 raises an alarm.

## How to run it

Needs Python 3.11 or newer, Node.js 24 or newer, and a Gemini API key.

```
pip install -r requirements.txt
python -m unittest
python -m uvicorn api:app --port 8000
python -m streamlit run app.py
npx --allow-scripts=sqlite3 n8n@2.50.17
```

Run the last three in separate terminals. npm 12 blocks install scripts by default, so the last command allows the one that n8n needs for its database. Then, in n8n at http://localhost:5678:

1. Create a workflow, open the **...** menu, choose **Import**, then **From file**, and pick `n8n/line-watch-agent.json`. Choose **Skip** if n8n offers its connector.
2. Open the **Gemini** node and add a credential with the API key. The file uses Gemini 3.5 Flash-Lite, because one alarm takes about four model calls and the larger Flash models allow few free calls per day.
3. Publish the workflow. The first report appears in the app after about a minute.

To use a local model, replace the **Gemini** node with **Ollama Chat Model** and pick a model that supports tool calling. Nothing else changes.

## How to run it online

A hosted n8n cannot reach `api.py` on a laptop, so Streamlit sends the data with each request.

1. Import `n8n/line-watch-online.json` in the hosted n8n. In **Dari Streamlit**, create a Header Auth credential with the name `x-line-watch-key` and a long random value. Add the Gemini key in **Gemini**, then publish.
2. Deploy `app.py` on Streamlit Community Cloud with these secrets:

```toml
[n8n]
url = "https://YOUR-NAME.app.n8n.cloud/webhook/line-watch-online"
key = "the same random value"
```

3. Choose a unit with a waiting alarm and press **Buat laporan** to have the agent write it up. There is no schedule and the agent has no tools in this version. Stored data are lost when the app restarts.

## Files

| File | Content |
|---|---|
| `spc.py` | Control limits, Western Electric rules, Cpk |
| `data/currency_wars.json` | Month-end rates per SDR for six currencies, April 2021 to November 2026 |
| `core.py` | Simulated data and system signals, SQLite storage, alarms, number check |
| `api.py` | HTTP endpoints for n8n |
| `app.py` | Streamlit app |
| `n8n/line-watch-agent.json` | Workflow: two triggers, one agent, three tools |
| `n8n/line-watch-online.json` | Smaller workflow for a hosted n8n: one webhook, one agent |
| `test_line_watch.py` | Tests, including the table above |

## Data source

Rates come from [Currency Wars](https://github.com/Febrianggi/currency-wars), which reads the [XE currency tables](https://www.xe.com/currencytables/?from=XDR) with the SDR as base.

## Limitations

- The systems are not machines. Exchange rates only show how the method handles a real, untidy signal.
- Weights, specification (394 to 406 grams), and reaction plans are made up for this demo.
- Limits come from the first 25 subgroups without removing unusual points. A real phase I study does that first.
- The rules assume independent subgroups. Autocorrelated data give more false alarms.
- The number check covers decimals only. It does not judge whether a sentence is right.
- System limits use 25 months, which is a short base for a monthly signal.
- The API has no login, so keep it on the local machine.
