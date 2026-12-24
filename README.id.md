# Pemantauan Proses dengan Peta Kendali dan AI Agent

[Inggris](README.md) | [Indonesia](README.id.md)

Sistem kecil untuk satu pekerjaan yang berulang: memeriksa data proses, menilai apakah sebuah alarm penting, lalu menuliskannya. Python menghitung peta kendali. Agent di n8n membaca hasilnya, mencari langkah tindakan, menulis laporan singkat, dan mengusulkan satu tindakan. Manusia menyetujui atau menolak usulan itu di Streamlit. Ada dua jenis unit: tiga line pengisian hasil simulasi, dan enam sistem yang sinyalnya memakai data kurs asli sebagai pengganti.

## Temuan utama

Rata-rata jumlah subgrup sampai alarm pertama, dari 4.000 simulasi per baris (`python -m unittest`):

| Aturan yang dipakai | Proses stabil | Rata-rata bergeser 1 sigma dari rata-rata subgrup |
|---|---|---|
| Satu titik di luar 3 sigma | 368,8 (teori 370,4) | 42,8 (teori 43,9) |
| Keempat aturan Western Electric | 90,0 (teori 91,75) | 9,3 (teori 9,22) |

- Memakai keempat aturan menemukan pergeseran sekitar 4,6 kali lebih cepat, tetapi alarm palsunya sekitar 4 kali lebih banyak. Dengan satu subgrup tiap 30 menit, line stabil yang berjalan 24 jam akan memberi alarm palsu kira-kira tiap dua hari.
- Untuk data kurs, pilihan sinyal lebih menentukan daripada aturannya. Batas pada nilai kurs memberi alarm di 250 dari 258 bulan, karena kurs terus bergeser. Batas pada persen perubahan bulanan memberi alarm di 9 dari 252 bulan.
- Supaya pesan tidak berulang, agent melaporkan satu episode sekali saja, dan melapor lagi hanya bila ada aturan baru yang terlanggar.

Nilai teori: Champ dan Woodall (1987), *Exact Results for Shewhart Control Charts with Supplementary Runs Rules*, Technometrics 29(4).

## Cara kerja

```
Streamlit (app.py) ── pertanyaan ──> webhook n8n ─┐
                                                  ├─> Agent kualitas ──> POST /reports ──> Laporan agent
n8n, tiap menit ──> GET /alerts ──────────────────┘        │
                                                           ├─ data_unit         GET  /line/{unit}
                                                           ├─ baca_sop          GET  /sop/{unit}/{rule}
                                                           └─ usulkan_tindakan  POST /actions ──> Usulan tindakan
```

- **Model bahasa tidak menghitung.** Batas, aturan, dan Cpk berasal dari `spc.py`.
- **Agent tidak bisa menyetujui.** Satu-satunya alat tulisnya membuat usulan berstatus `menunggu`.
- **Angka diperiksa.** Angka desimal di laporan yang tidak ada di data ditampilkan sebagai peringatan.

## Cara membaca aplikasi

| Label | Arti |
|---|---|
| Sumber data | **Line pengisian (simulasi)** atau **Sistem (data kurs)** |
| Unit | Line A sampai C, atau sistem S1 sampai S6 |
| Rata-rata (gram) | Peta X-bar: rata-rata lima berat per subgrup |
| Rentang R (gram) | Peta R: sebaran di dalam subgrup |
| Perubahan (% per bulan) | Peta individual untuk sistem: persen perubahan bulanan |
| Selisih (poin %) | Moving range: jarak antara dua bulan berurutan |
| Belah ketupat merah | Ada aturan yang terlanggar di titik itu (arahkan kursor untuk melihatnya) |
| Tanya agent | Kirim pertanyaan ke agent |
| Usulan tindakan | Usulan, dengan tombol **Setujui** dan **Tolak** |
| Laporan agent | Laporan yang ditulis agent |
| Tambah data | **Tambah satu subgrup** (simulasi), **Maju satu bulan** (bulan asli berikutnya), atau **Ulang dari data awal** |

Data awal berisi satu line stabil (A), satu line yang drift (B), dan satu line dengan subgrup terakhir yang melebar (C). Data sistem dimulai pada April 2026 dan bisa diputar maju sampai November 2026.

| Sistem | S1 | S2 | S3 | S4 | S5 | S6 |
|---|---|---|---|---|---|---|
| Kurs yang dipakai sebagai sinyal | IDR | MYR | SGD | INR | KRW | JPY |

Tekan **Maju satu bulan** sekali di S1 untuk memunculkan alarm.

## Cara menjalankan

Perlu Python 3.11 atau lebih baru, Node.js 24 atau lebih baru, dan API key Gemini.

```
pip install -r requirements.txt
python -m unittest
python -m uvicorn api:app --port 8000
python -m streamlit run app.py
npx --allow-scripts=sqlite3 n8n@2.50.17
```

Jalankan tiga perintah terakhir di terminal terpisah. npm 12 memblokir skrip pemasangan secara bawaan, jadi perintah terakhir mengizinkan satu skrip yang dibutuhkan n8n untuk database-nya. Lalu di n8n, http://localhost:5678:

1. Buat workflow, buka menu **...**, pilih **Import**, lalu **From file**, dan pilih `n8n/line-watch-agent.json`. Pilih **Skip** bila n8n menawarkan connector.
2. Buka node **Gemini** dan tambahkan credential berisi API key. File ini memakai Gemini 3.5 Flash-Lite, karena satu alarm butuh sekitar empat panggilan model dan model Flash yang lebih besar hanya memberi sedikit panggilan gratis per hari.
3. Publish workflow. Laporan pertama muncul di aplikasi setelah sekitar satu menit.

Untuk memakai model lokal, ganti node **Gemini** dengan **Ollama Chat Model** dan pilih model yang mendukung tool calling. Bagian lain tidak berubah.

## Cara menjalankan online

n8n yang online tidak bisa menjangkau `api.py` di laptop, jadi Streamlit mengirim datanya bersama setiap permintaan.

1. Impor `n8n/line-watch-online.json` di n8n online. Di **Dari Streamlit**, buat credential Header Auth dengan nama `x-line-watch-key` dan nilai acak yang panjang. Tambahkan key Gemini di **Gemini**, lalu publish.
2. Deploy `app.py` di Streamlit Community Cloud dengan secrets ini:

```toml
[n8n]
url = "https://NAMA-KAMU.app.n8n.cloud/webhook/line-watch-online"
key = "nilai acak yang sama"
```

3. Pilih unit yang alarmnya menunggu, lalu tekan **Buat laporan** supaya agent menulis laporannya. Versi ini tidak punya jadwal, dan agent-nya tidak memakai alat. Data yang tersimpan hilang saat aplikasi dimulai ulang.

## Isi repo

| File | Isi |
|---|---|
| `spc.py` | Batas kendali, aturan Western Electric, Cpk |
| `data/currency_wars.json` | Kurs akhir bulan per SDR untuk enam mata uang, April 2021 sampai November 2026 |
| `core.py` | Data simulasi dan sinyal sistem, penyimpanan SQLite, alarm, pemeriksaan angka |
| `api.py` | Endpoint HTTP untuk n8n |
| `app.py` | Aplikasi Streamlit |
| `n8n/line-watch-agent.json` | Workflow: dua pemicu, satu agent, tiga alat |
| `n8n/line-watch-online.json` | Workflow yang lebih kecil untuk n8n online: satu webhook, satu agent |
| `test_line_watch.py` | Pengujian, termasuk tabel di atas |

## Sumber data

Data kurs berasal dari [Currency Wars](https://github.com/Febrianggi/currency-wars), yang membaca [tabel mata uang XE](https://www.xe.com/currencytables/?from=XDR) dengan basis SDR.

## Keterbatasan

- Sistem di sini bukan mesin. Data kurs hanya menunjukkan cara metode ini menghadapi sinyal asli yang tidak rapi.
- Berat, spesifikasi (394 sampai 406 gram), dan langkah tindakan dibuat khusus untuk demo ini.
- Batas dihitung dari 25 subgrup pertama tanpa membuang titik yang tidak biasa. Studi fase I yang sebenarnya melakukan itu lebih dulu.
- Aturan mengasumsikan subgrup saling bebas. Data yang berautokorelasi memberi lebih banyak alarm palsu.
- Pemeriksaan angka hanya mencakup desimal, dan tidak menilai apakah kalimatnya benar.
- Batas untuk sistem memakai 25 bulan, dasar yang pendek untuk sinyal bulanan.
- API tidak memakai login, jadi biarkan hanya berjalan di komputer lokal.
