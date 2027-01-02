import html as html_lib
import importlib
import inspect
import io
import os
import zlib
import difflib
import hmac
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pandas as pd
import plotly.express as px
import streamlit as st

import arsip
import salinan
import maintenance
import tiara
import tim

# Setelah pembaruan, Streamlit Cloud menjalankan app.py baru tetapi bisa masih memegang modul lama di memori.
# Urutannya mengikuti ketergantungan: modul yang dipakai modul lain dimuat lebih dulu.
_MODUL = (tiara, maintenance, tim, arsip, salinan)
if any(getattr(m, 'VERSI_BERKAS', None) != os.path.getmtime(m.__file__) for m in _MODUL):
    for _m in _MODUL: importlib.reload(_m)

st.set_page_config(
    page_title="Productivity & KPI Tracker",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# =============================================================================
#  KONSTANTA & IDENTITAS VISUAL
# =============================================================================
WIB = timezone(timedelta(hours=7))  # server cloud berjalan di UTC -> paksa WIB
SOURCE_COLS = ['PMS', 'PMG', 'FNA', 'BPS', 'TS']
CATEGORY_ORDER = ["Zero", "Very Poor", "Poor", "Good"]  # urutan keparahan (kritis -> aman)
RAW_COLS = ['Source', 'Ticket ID', 'Site ID', 'Site Name', 'Nama PIC', 'Status',
            'Take Over Date', 'Check In At', 'Tanggal Utama', 'NOP Tiket']
SOURCE_LABELS = ['BPS (Tiara)', 'TS (Tiara)', 'FNA (Tiara)', 'PM Site', 'PM Genset']
N_SOURCES = len(SOURCE_LABELS)

SOURCE_COLORS = {
    'PMS': '#1B3A6B', 'PMG': '#3F7CC4', 'FNA': '#159A8C', 'BPS': '#94A3B8', 'TS': '#C58B2A',
}

CATEGORY_META = {
    "Zero": dict(
        slug="zero", emoji="🔴", color="#B42318", soft="#F9D0CB", ink="#7F1409",
        remark="URGENT", rule="Rasio = 0 (belum ada tiket)",
        wa_title="🚨 *URGENT | ZERO PRODUCTIVITY* 🚨",
        wa_note="Belum ada tiket tercatat pada periode ini. Wajib eskalasi & tindak lanjut HARI INI. "
                "Mohon balas dengan rencana & ETA di grup ini.",
    ),
    "Very Poor": dict(
        slug="vpoor", emoji="🟠", color="#D4501A", soft="#FCDCC8", ink="#8A340B",
        remark="URGENT", rule="0 < Rasio < 0.20",
        wa_title="🚨 *URGENT | VERY POOR* 🚨",
        wa_note="Rasio di bawah 0.20. Segera susun rencana kejar target & laporkan progres hari ini. "
                "Mohon balas dengan rencana & ETA di grup ini.",
    ),
    "Poor": dict(
        slug="poor", emoji="🟡", color="#D99A00", soft="#FCEFC4", ink="#6E4B00",
        remark="WARNING", rule="0.20 ≤ Rasio < 1.00",
        wa_title="⚠️ *WARNING | POOR* ⚠️",
        wa_note="Rasio 0.20 - 0.99, belum mencapai target. Mohon percepat penyelesaian tiket.",
    ),
    "Good": dict(
        slug="good", emoji="🟢", color="#0F8A5F", soft="#D8F0E4", ink="#085A3E",
        remark="ON TRACK", rule="Rasio ≥ 1.00",
        wa_title="✅ *ON TRACK | GOOD PRODUCTIVITY* ✅",
        wa_note="Rasio ≥ 1.0. Terima kasih atas kinerjanya, mohon pertahankan.",
    ),
}
REMARK_CLASS = {"URGENT": "r-urgent", "WARNING": "r-warn", "ON TRACK": "r-ok"}

WA_LINE = "━━━━━━━━━━━━━━━━━━━━━━"
WA_FOOTER = "Terima kasih atas dedikasinya rekan-rekan. Tetap semangat dan selalu jaga keselamatan kerja! 🚀"
WA_MAX_CHARS = 2800      # batas aman per pesan agar nyaman dibaca di WhatsApp
WA_LINK_LIMIT = 7800     # batas panjang URL wa.me


# =============================================================================
#  CSS  (tema enterprise: navy / cobalt, status semantik merah-oranye-kuning-hijau)
# =============================================================================
APP_CSS = '''
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');
:root{--ink:#0B1F3A;--slate:#51627A;--mist:#F4F6FA;--surface:#FFFFFF;--line:#DDE3EC;--cobalt:#1E4FB5;--zero:#B42318;--vpoor:#D4501A;--poor:#D99A00;--good:#0F8A5F;}
.stApp{background:var(--mist);color:var(--ink);}
.stApp,.stApp p,.stApp li,.stApp label,.stApp input,.stApp textarea,.stApp button,.stApp h1,.stApp h2,.stApp h3,.stApp h4{font-family:'IBM Plex Sans',-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif;}
[data-testid="stMainBlockContainer"],.block-container{padding-top:1.4rem;padding-bottom:3rem;max-width:1500px;}
[data-testid="stHeader"]{background:transparent;}
footer,.stDeployButton,.stAppDeployButton{visibility:hidden;}
.stApp button:focus-visible,.stApp a:focus-visible{outline:2px solid var(--cobalt);outline-offset:2px;}

section[data-testid="stSidebar"]{background:var(--surface);border-right:1px solid var(--line);}
.sb-title{font-size:13.5px;font-weight:700;color:var(--ink);margin:20px 0 2px;}
.sb-hint{font-size:12px;color:var(--slate);margin-bottom:8px;line-height:1.5;}
.sb-ref{font-size:12.5px;color:var(--ink);background:#EEF3FC;border:1px solid #D5E0F5;border-radius:8px;padding:9px 12px;margin-bottom:12px;line-height:1.5;}
.rd{display:flex;align-items:center;gap:8px;font-size:12.5px;padding:6px 0;border-bottom:1px solid #EEF2F7;}
.rd i{width:8px;height:8px;border-radius:50%;background:#C3CCD9;flex:none;}
.rd i.on{background:var(--good);}
.rd i.warn{background:var(--poor);}
.rd span{flex:1;color:var(--ink);}
.rd em{font-style:normal;color:var(--slate);font-variant-numeric:tabular-nums;}
.tgt{background:#EEF3FC;border:1px solid #D5E0F5;border-radius:8px;padding:10px 12px;font-size:13px;line-height:1.5;margin-top:6px;}
.tgt b{color:var(--cobalt);}

.hero{background:var(--ink);color:#fff;border-radius:12px;padding:22px 28px;display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap;border-bottom:3px solid var(--cobalt);}
.hero-title{font-size:26px;font-weight:600;letter-spacing:-0.01em;color:#fff;line-height:1.25;}
.hero-sub{font-size:14px;color:#B8C4D6;margin-top:5px;max-width:580px;line-height:1.5;}
.hero-meta{display:flex;gap:30px;flex-wrap:wrap;}
.hero-meta div{display:flex;flex-direction:column;gap:2px;}
.hero-meta span{font-size:12px;color:#93A4BD;}
.hero-meta b{font-size:15px;font-weight:600;color:#fff;font-variant-numeric:tabular-nums;}

.note{border-radius:10px;padding:12px 16px;font-size:13.5px;line-height:1.6;border:1px solid var(--line);border-left-width:4px;background:var(--surface);margin:12px 0;color:var(--ink);}
.note.crit{border-left-color:var(--zero);background:#FEF6F5;}
.note.warn{border-left-color:var(--poor);background:#FFFBEF;}
.note.ok{border-left-color:var(--good);background:#F3FBF7;}
.note.info{border-left-color:var(--cobalt);background:#F3F7FE;}

.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));background:var(--surface);border:1px solid var(--line);border-radius:12px;margin:14px 0 12px;}
.kpi{padding:16px 22px;border-right:1px solid var(--line);}
.kpi:last-child{border-right:0;}
.kpi-l{font-size:12.5px;color:var(--slate);font-weight:500;}
.kpi-v{font-size:30px;line-height:1.15;font-weight:600;color:var(--ink);font-variant-numeric:tabular-nums;margin:4px 0 2px;}
.kpi-s{font-size:12px;color:var(--slate);}

.health{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:18px 22px;margin-bottom:12px;}
.health-h{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:12px;}
.health-h b{font-size:14.5px;font-weight:600;}
.health-h span{font-size:12.5px;color:var(--slate);}
.bar{display:flex;height:16px;border-radius:8px;overflow:hidden;background:#E8EDF4;gap:2px;}
.seg{display:block;height:100%;}
.lgs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin-top:16px;}
.lg{border-left:3px solid;padding-left:12px;}
.lg-t{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--slate);font-weight:500;flex-wrap:wrap;}
.lg-t em{font-style:normal;font-size:10.5px;font-weight:700;padding:1px 8px;border-radius:999px;}
.lg-n{font-size:24px;font-weight:600;font-variant-numeric:tabular-nums;line-height:1.3;}
.lg-n small{font-size:12px;font-weight:500;color:var(--slate);margin-left:6px;}
.r-urgent{background:#F9D0CB;color:#7F1409;}
.r-warn{background:#FCEFC4;color:#6E4B00;}
.r-ok{background:#D8F0E4;color:#085A3E;}

.sec{margin:26px 0 10px;}
.sec h3{font-size:17px;font-weight:600;margin:0;color:var(--ink);line-height:1.35;}
.sec p{font-size:13px;color:var(--slate);margin:3px 0 0;line-height:1.5;}

.chip{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;margin-right:6px;}
.chip.zero{background:#F9D0CB;color:#7F1409;}
.chip.vpoor{background:#FCDCC8;color:#8A340B;}
.chip.poor{background:#FCEFC4;color:#6E4B00;}
.chip.good{background:#D8F0E4;color:#085A3E;}
.legend{margin:6px 0 12px;}

.cb{display:flex;align-items:center;gap:12px;flex-wrap:wrap;background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--cobalt);border-radius:10px;padding:12px 16px;margin:8px 0 10px;}
.cb b{font-size:15px;font-weight:600;}
.cb .rule{color:var(--slate);font-size:13px;}
.cb .cnt{margin-left:auto;font-weight:600;font-variant-numeric:tabular-nums;}
.ml{display:flex;justify-content:space-between;font-size:12.5px;color:var(--slate);margin:14px 0 6px;font-weight:500;}
.ml b{color:var(--ink);font-weight:600;}

.rt{width:100%;border-collapse:collapse;font-size:13px;}
.rt th{text-align:left;font-weight:600;color:var(--slate);padding:8px 10px;border-bottom:1px solid var(--line);font-size:12px;}
.rt td{padding:9px 10px;border-bottom:1px solid #EEF2F7;vertical-align:top;line-height:1.5;}

.stTabs [data-baseweb="tab-list"]{gap:6px;border-bottom:1px solid var(--line);}
.stTabs [data-baseweb="tab"]{height:46px;padding:0 18px;font-weight:600;color:var(--slate);}
.stTabs [aria-selected="true"]{color:var(--cobalt);}
.stTabs [data-baseweb="tab-highlight"]{background-color:var(--cobalt);height:3px;}
[data-testid="stExpander"]{border:1px solid var(--line);border-radius:10px;background:var(--surface);}
[data-testid="stAlert"]{border-radius:10px;}
[data-testid="stDataFrame"]{border:1px solid var(--line);border-radius:10px;overflow:hidden;}
.stDownloadButton button,.stLinkButton a{border-radius:8px;font-weight:600;border:1px solid var(--cobalt);}
section[data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"]{border:1.5px dashed #AFC0DD;border-radius:10px;background:#F8FAFD;}

@media (max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr));}.kpi{border-bottom:1px solid var(--line);}.lgs{grid-template-columns:repeat(2,minmax(0,1fr));}.hero-title{font-size:21px;}}
'''

def collapse(s):
    return "".join(line.strip() for line in str(s).strip().splitlines())

def esc(x):
    return html_lib.escape(str(x)).replace("$", "&#36;")

def render(s):
    st.markdown(collapse(s), unsafe_allow_html=True)

st.markdown(f"<style>{collapse(APP_CSS)}</style>", unsafe_allow_html=True)

def _stretch(fn):
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return {}
    if "use_container_width" in params:
        return {"use_container_width": True}
    if "width" in params:
        return {"width": "stretch"}
    return {}

DF_KW = _stretch(st.dataframe)
PLOT_KW = _stretch(st.plotly_chart)
BTN_KW = _stretch(st.download_button)
LINK_KW = _stretch(st.link_button) if hasattr(st, "link_button") else {}

def show_df(data, hide_index=False):
    st.dataframe(data, hide_index=hide_index, **DF_KW)

def show_chart(fig):
    st.plotly_chart(fig, theme=None, **PLOT_KW)

def show_code(text):
    try:
        st.code(text, language=None, wrap_lines=True)
    except TypeError:
        st.code(text, language=None)

def panel():
    try:
        return st.container(border=True)
    except TypeError:
        return st.container()

def style_cells(styler, func, subset=None):
    fn = styler.map if hasattr(styler, "map") else styler.applymap
    return fn(func, subset=subset) if subset is not None else fn(func)

def calculate_ratio(total_tickets, target_days):
    if target_days == 0: return 0
    return total_tickets / target_days

def get_productivity_category(ratio):
    if ratio >= 1.0: return "Good"
    elif 0.2 <= ratio < 1.0: return "Poor"
    elif 0 < ratio < 0.2: return "Very Poor"
    else: return "Zero"

def normalize_name(name):
    return str(name).strip().title()

@st.cache_data(show_spinner="Membaca export Tiara...")
def read_tiara_cached(file_bytes, file_name):
    return tiara.read_tiara(file_bytes, file_name)

def format_nop(x):
    x = str(x).strip()
    if x.lower() in ['nan', '', 'none', 'nat', '-', '<na>']: return 'Tidak Terdeteksi'
    if not x.lower().startswith('nop'): return 'NOP ' + x.title()
    return 'NOP ' + x[4:].strip().title()

@st.cache_data(show_spinner=False)
def process_swfm_file(file_bytes):
    try:
        df = tiara.read_table(file_bytes, na_values=['-'])
        if df.empty: return pd.DataFrame()
        ticket = df.iloc[:, 1]
        site_id = df.iloc[:, 4]
        site_name = df.iloc[:, 5]
        pic = df.iloc[:, 17]
        take_over = df.iloc[:, 35]
        check_in = df.iloc[:, 36]
        valid_mask = check_in.notna()
        ticket_series = ticket[valid_mask].astype(str)
        source_series = ticket_series.apply(lambda x: 'BPS' if x.startswith('BPS') else ('TS' if x.startswith('TS') else 'TS'))
        sub = pd.DataFrame({
            'Source': source_series,
            'Ticket ID': ticket[valid_mask],
            'Site ID': site_id[valid_mask],
            'Site Name': site_name[valid_mask],
            'Nama PIC': pic[valid_mask],
            'Status': 'Visit',
            'Take Over Date': take_over[valid_mask],
            'Check In At': check_in[valid_mask],
            'Tanggal Utama': check_in[valid_mask]
        })
        return sub
    except Exception as e:
        st.error(f"Error pembacaan Ticket SWFM: {e}")
        return pd.DataFrame()

@st.cache_data(show_spinner=False)
def process_pms_file(file_bytes):
    try:
        df = tiara.read_table(file_bytes, na_values=['-'])
        if df.empty: return pd.DataFrame()
        ticket = df['Ticket No'] if 'Ticket No' in df.columns else df.iloc[:, 4]
        site_id = df['Site'] if 'Site' in df.columns else df.iloc[:, 5]
        site_name = df['Site Name'] if 'Site Name' in df.columns else df.iloc[:, 6]
        status = df['Status'] if 'Status' in df.columns else df.iloc[:, 13]
        tanggal = df['Submitted Date'] if 'Submitted Date' in df.columns else df.iloc[:, 14]
        pic = df['PIC'] if 'PIC' in df.columns else df.iloc[:, 15]
        valid_status = ['waiting approval amesty', 'submitted', 'closed']
        valid_mask = status.astype(str).str.lower().isin(valid_status)
        sub = pd.DataFrame({
            'Source': 'PMS',
            'Ticket ID': ticket[valid_mask],
            'Site ID': site_id[valid_mask],
            'Site Name': site_name[valid_mask],
            'Nama PIC': pic[valid_mask],
            'Status': status[valid_mask],
            'Take Over Date': pd.NaT,
            'Check In At': pd.NaT,
            'Tanggal Utama': tanggal[valid_mask]
        })
        return sub
    except Exception as e:
        st.error(f"Error pembacaan PM Site: {e}")
        return pd.DataFrame()

@st.cache_data(show_spinner=False)
def process_pmg_file(file_bytes):
    try:
        df = tiara.read_table(file_bytes, na_values=['-'])
        if df.empty: return pd.DataFrame()
        ticket = df['Ticket No'] if 'Ticket No' in df.columns else df.iloc[:, 4]
        site_id = df['Site'] if 'Site' in df.columns else df.iloc[:, 5]
        site_name = df['Site Name'] if 'Site Name' in df.columns else df.iloc[:, 6]
        status = df['Status'] if 'Status' in df.columns else df.iloc[:, 14]
        tanggal = df['Submitted Date'] if 'Submitted Date' in df.columns else df.iloc[:, 15]
        pic = df['PIC'] if 'PIC' in df.columns else df.iloc[:, 16]
        valid_status = ['waiting approval amesty', 'submitted', 'closed']
        valid_mask = status.astype(str).str.lower().isin(valid_status)
        sub = pd.DataFrame({
            'Source': 'PMG',
            'Ticket ID': ticket[valid_mask],
            'Site ID': site_id[valid_mask],
            'Site Name': site_name[valid_mask],
            'Nama PIC': pic[valid_mask],
            'Status': status[valid_mask],
            'Take Over Date': pd.NaT,
            'Check In At': pd.NaT,
            'Tanggal Utama': tanggal[valid_mask]
        })
        return sub
    except Exception as e:
        st.error(f"Error pembacaan PM Genset: {e}")
        return pd.DataFrame()

def read_pm(files, slot):
    """Kumpulkan tiket PMS/PMG; jenisnya mengikuti nomor tiket, bukan tempat unggahnya."""
    frames = {}
    for f in files or []:
        data = f.getvalue()
        try:
            rows = read_maintenance_cached(data)
        except Exception as e:
            master_notices.append(("crit", f"File <b>{esc(f.name)}</b> tidak terbaca: {esc(e)}"))
            continue
        if rows is None:        # format PM lama
            rows = process_pms_file(data) if slot == 'PMS' else process_pmg_file(data)
            frames.setdefault(slot, []).append(rows)
            continue
        if rows.attrs['tanpa_submit']:
            master_notices.append(("warn", f"<b>{rows.attrs['tanpa_submit']} tiket</b> pada {esc(f.name)} tidak punya waktu submit di kolom "
                                           "<b>Field Submit Time</b>, jadi tanggalnya memakai <b>Schedule Date</b>."))
        for src in maintenance.SOURCES:
            part = rows[rows['Source'] == src]
            if len(part): frames.setdefault(src, []).append(part)
        if rows.empty: frames.setdefault(slot, []).append(rows)
    return frames

@st.cache_data(show_spinner=False)
def read_maintenance_cached(file_bytes):
    df = tiara.read_table(file_bytes, dtype=str)
    return maintenance.kpi_rows(df) if maintenance.is_maintenance(df) else None

@st.cache_data(show_spinner=False)
def process_fna_file(file_bytes):
    try:
        df = tiara.read_table(file_bytes, na_values=['-'])
        if df.empty: return pd.DataFrame()
        ticket = df['No ticket'] if 'No ticket' in df.columns else df.iloc[:, 0]
        site_id = df['Site'] if 'Site' in df.columns else df.iloc[:, 1]
        site_name = df['Site name'] if 'Site name' in df.columns else df.iloc[:, 2]
        status = df['Status'] if 'Status' in df.columns else df.iloc[:, 33]
        tanggal = df['Submit time'] if 'Submit time' in df.columns else df.iloc[:, 26]
        pic = df['User submitter'] if 'User submitter' in df.columns else df.iloc[:, 27]
        checkin_time = df['Checkin time'] if 'Checkin time' in df.columns else df.iloc[:, 23]
        valid_mask = status.astype(str).str.lower() == 'closed'
        sub = pd.DataFrame({
            'Source': 'FNA',
            'Ticket ID': ticket[valid_mask],
            'Site ID': site_id[valid_mask],
            'Site Name': site_name[valid_mask],
            'Nama PIC': pic[valid_mask],
            'Status': status[valid_mask],
            'Take Over Date': pd.NaT,
            'Check In At': checkin_time[valid_mask],
            'Tanggal Utama': tanggal[valid_mask]
        })
        return sub
    except Exception as e:
        st.error(f"Error pembacaan Export List Ticket (FNA): {e}")
        return pd.DataFrame()

def section_title(title, desc=None):
    d = f"<p>{esc(desc)}</p>" if desc else ""
    render(f'<div class="sec"><h3>{esc(title)}</h3>{d}</div>')

def note(kind, html_text):
    render(f'<div class="note {kind}">{html_text}</div>')

def fmt_period(a, b):
    if a.year == b.year:
        return f"{a:%d %b} – {b:%d %b %Y}"
    return f"{a:%d %b %Y} – {b:%d %b %Y}"

def describe_nops(selected, available, max_names=3):
    if not selected: return "Semua NOP"
    if available and set(selected) == set(available): return f"Semua NOP ({len(available)})"
    if len(selected) <= max_names: return ", ".join(selected)
    return f"{len(selected)} NOP terpilih"

def render_hero(period_txt, target_days, area_txt, n_sources):
    render(f'''
    <div class="hero">
      <div>
        <div class="hero-title">Master Productivity &amp; KPI Tracker</div>
        <div class="hero-sub">Monitoring produktivitas PIC lintas sumber tiket Tiara (BPS, TS, FNA), PM Site, dan PM Genset.</div>
      </div>
      <div class="hero-meta">
        <div><span>Periode</span><b>{esc(period_txt)}</b></div>
        <div><span>Target evaluasi</span><b>{target_days} hari</b></div>
        <div><span>Area</span><b>{esc(area_txt)}</b></div>
        <div><span>Sumber data</span><b>{n_sources} dari {N_SOURCES}</b></div>
      </div>
    </div>
    ''')

def kpi_strip(items):
    cells = "".join(
        f'<div class="kpi"><div class="kpi-l">{esc(l)}</div><div class="kpi-v">{esc(v)}</div><div class="kpi-s">{esc(s)}</div></div>'
        for l, v, s in items
    )
    render(f'<div class="kpis">{cells}</div>')

def health_bar(counts, total):
    segs, legend = "", ""
    for cat in CATEGORY_ORDER:
        n = counts.get(cat, 0)
        m = CATEGORY_META[cat]
        pct = (n / total * 100) if total else 0
        if n:
            segs += f'<span class="seg" style="width:{pct:.2f}%;background:{m["color"]}" title="{cat}: {n} PIC ({pct:.0f}%)"></span>'
        legend += (
            f'<div class="lg" style="border-color:{m["color"]}">'
            f'<div class="lg-t">{cat}<em class="{REMARK_CLASS[m["remark"]]}">{m["remark"]}</em></div>'
            f'<div class="lg-n">{n}<small>PIC ({pct:.0f}%)</small></div></div>'
        )
    render(
        f'<div class="health"><div class="health-h"><b>Distribusi status produktivitas</b>'
        f'<span>{total} PIC pada area terpilih</span></div>'
        f'<div class="bar">{segs}</div><div class="lgs">{legend}</div></div>'
    )

def build_insight(b, target_days):
    total = len(b)
    if total == 0: return None
    vc = b['Kategori Produktivitas'].value_counts()
    z, vp, p, g = (int(vc.get(c, 0)) for c in CATEGORY_ORDER)
    urgent = z + vp
    pct = g / total * 100
    gap = int(b['Sisa Target'].sum())
    if urgent > 0:
        worst = b[b['Kategori Produktivitas'].isin(['Zero', 'Very Poor'])].groupby('NOP').size().sort_values(ascending=False)
        area = f" Area dengan PIC urgent terbanyak: <b>{esc(worst.index[0])}</b> ({int(worst.iloc[0])} PIC)." if len(worst) else ""
        return "crit", (
            f"<b>{urgent} PIC berstatus URGENT</b> (Zero {z}, Very Poor {vp}) memerlukan eskalasi hari ini.{area} "
            f"Secara keseluruhan <b>{g} dari {total} PIC ({pct:.0f}%)</b> berstatus Good, dengan total kekurangan "
            f"<b>{gap} tiket</b> terhadap target {target_days} hari per PIC."
        )
    if p > 0:
        return "warn", (
            f"Tidak ada PIC URGENT. <b>{p} PIC berstatus WARNING</b> (Poor) perlu mengejar target. "
            f"<b>{g} dari {total} PIC ({pct:.0f}%)</b> sudah Good; kekurangan total <b>{gap} tiket</b> "
            f"terhadap target {target_days} hari per PIC."
        )
    return "ok", f"Seluruh <b>{total} PIC</b> telah mencapai rasio Good (≥ 1.0). Pertahankan kinerjanya."

def style_fig(fig, height=430, rotate=True):
    fig.update_layout(
        template="plotly_white",
        font=dict(family="IBM Plex Sans, Segoe UI, Arial, sans-serif", size=12, color="#0B1F3A"),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        height=height, margin=dict(l=8, r=8, t=64, b=8),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title_text=""),
        title=dict(x=0, xanchor="left", font=dict(size=15)),
    )
    fig.update_xaxes(showgrid=False, title_text=None, **({"tickangle": -45} if rotate else {}))
    fig.update_yaxes(gridcolor="#E7ECF3", zeroline=False)
    return fig

def cat_cell_style(val):
    m = CATEGORY_META.get(val)
    return f"background-color:{m['soft']};color:{m['ink']};font-weight:600" if m else ''

def remark_cell_style(val):
    cat = {"URGENT": "Zero", "WARNING": "Poor", "ON TRACK": "Good"}.get(val)
    return cat_cell_style(cat) if cat else ''

def ratio_cell_style(val):
    m = CATEGORY_META[get_productivity_category(val)]
    return f"color:{m['ink']};font-weight:700"

def matrix_cell_style(val):
    if isinstance(val, str):
        if val == 'Good': return cat_cell_style('Good')
        if val == 'Bad': return cat_cell_style('Zero')
        return ''
    return cat_cell_style(get_productivity_category(val))

def wa_sorted(df, cat):
    asc = cat != "Good"
    return df.sort_values(['Ratio', 'Total Tiket', 'Nama PIC'], ascending=[asc, asc, True])

def wa_header(nops_display, d_start, d_end, waktu_str, target_days):
    return (
        "📊 *DAILY PRODUCTIVITY REPORT* 📊\n"
        f"📍 *Area / NOP:* {nops_display}\n"
        f"🗓️ *Periode:* {d_start.strftime('%d %b %Y')} s/d {d_end.strftime('%d %b %Y')}\n"
        f"⏰ *Update:* {waktu_str}\n"
        f"🎯 *Target:* {target_days} Hari (Rasio Aman >= 1.0)\n"
        f"{WA_LINE}\n\n"
    )

def wa_name(row, tag):
    nm = str(row['Nama PIC'])
    return "@" + nm.replace(' ', '') if tag else nm

def wa_entry(i, row, cat, opts, target_days):
    m = CATEGORY_META[cat]
    total = int(row['Total Tiket'])
    nop_part = "" if opts.get('group_nop') else f" — *{row['NOP']}*"
    t = f"{i}. {m['emoji']} {wa_name(row, opts['tag'])}{nop_part}\n"
    if cat == "Good":
        surplus = max(total - target_days, 0)
        extra = f"Surplus *+{surplus}* tiket" if surplus else "Tepat target"
        t += f"   └ Total *{total}* | Rasio *{row['Ratio']:.2f}* | {extra}\n"
    else:
        t += f"   └ Total *{total}* | Rasio *{row['Ratio']:.2f}* | Kurang *{int(row['Sisa Target'])}* tiket\n"
    if opts['src']:
        t += "   └ " + " | ".join(f"{c}:{int(row[c])}" for c in SOURCE_COLS) + "\n"
    return t + "\n"

def wa_section_blocks(df_cat, cat, opts, target_days, lead_divider=False):
    m = CATEGORY_META[cat]
    pending = (f"{WA_LINE}\n" if lead_divider else "")
    pending += f"{m['wa_title']}\n_{m['wa_note']}_\n*Jumlah: {len(df_cat)} PIC*\n\n"
    blocks, idx = [], 0
    def add(entry):
        nonlocal pending
        blocks.append(pending + entry)
        pending = ""
    if opts['group_nop']:
        for nop, g in df_cat.groupby('NOP', sort=True):
            pending += f"📍 *{nop}* ({len(g)} PIC)\n"
            for _, row in g.iterrows():
                idx += 1
                add(wa_entry(idx, row, cat, opts, target_days))
    else:
        for _, row in df_cat.iterrows():
            idx += 1
            add(wa_entry(idx, row, cat, opts, target_days))
    return blocks

def wa_paginate(header, blocks, footer=WA_FOOTER, max_chars=WA_MAX_CHARS, title="📊 *DAILY PRODUCTIVITY REPORT*"):
    cont = f"{title} (lanjutan)\n" + WA_LINE + "\n\n"
    pages, cur, has_body = [], header, False
    for b in blocks:
        if has_body and len(cur) + len(b) > max_chars:
            pages.append(cur.rstrip() + "\n\n_… bersambung ke pesan berikutnya_\n")
            cur, has_body = cont, False
        if not has_body and b.startswith(WA_LINE + "\n"):
            b = b[len(WA_LINE) + 1:]
        cur += b
        has_body = True
    cur += f"{WA_LINE}\n{footer}"
    pages.append(cur)
    if len(pages) > 1:
        n = len(pages)
        pages = [p.replace("\n", f"\n_Bagian {i} dari {n}_\n", 1) for i, p in enumerate(pages, 1)]
    return pages

def build_wa_category(df, cat, opts, header, target_days):
    dfc = wa_sorted(df[df['Kategori Produktivitas'] == cat], cat)
    if dfc.empty: return []
    return wa_paginate(header, wa_section_blocks(dfc, cat, opts, target_days))

def build_wa_executive(df, cats, opts, header, target_days):
    total = len(df)
    counts = {c: int((df['Kategori Produktivitas'] == c).sum()) for c in CATEGORY_ORDER}
    pct = counts['Good'] / total * 100 if total else 0

    s = "📌 *RINGKASAN STATUS*\n"
    for c in CATEGORY_ORDER:
        m = CATEGORY_META[c]
        s += f"{m['emoji']} {c}: *{counts[c]}* PIC _({m['remark']})_\n"
    s += f"📈 *Compliance Rate:* {pct:.0f}% ({counts['Good']} dari {total} PIC Good)\n\n"
    blocks = [s]

    need = df[df['Kategori Produktivitas'].isin(['Zero', 'Very Poor', 'Poor'])].sort_values(['Ratio', 'Total Tiket', 'Nama PIC'])
    if need.empty:
        blocks.append("✅ *LUAR BIASA!* Seluruh personel telah mencapai Rasio *GOOD* (>= 1.0).\n\nPertahankan kinerjanya! 💪\n\n")
    elif opts['top3']:
        t = "⚠️ *TOP 3 PIC PERLU PERHATIAN UTAMA* ⚠️\n_Diharap untuk segera menyelesaikan / mengambil tiket:_\n\n"
        for i, (_, r) in enumerate(need.head(3).iterrows(), 1):
            t += f"{i}. {wa_name(r, opts['tag'])} ({r['NOP']}) ➔ Rasio: *{r['Ratio']:.2f}* (Total {int(r['Total Tiket'])} Tiket)\n"
        blocks.append(t + "\n")

    for c in CATEGORY_ORDER:
        if c in cats:
            dfc = wa_sorted(df[df['Kategori Produktivitas'] == c], c)
            if not dfc.empty:
                blocks += wa_section_blocks(dfc, c, opts, target_days, lead_divider=True)
    return wa_paginate(header, blocks)

def render_wa_pages(pages, key_prefix, file_stub):
    for i, page in enumerate(pages, 1):
        label = f"Pesan {i} dari {len(pages)}" if len(pages) > 1 else "Pesan siap kirim"
        render(f'<div class="ml"><b>{label}</b><span>{len(page):,} karakter</span></div>')
        show_code(page)
        c1, c2 = st.columns(2)
        with c1:
            link = "https://wa.me/?text=" + quote(page)
            if hasattr(st, "link_button") and len(link) <= WA_LINK_LIMIT:
                st.link_button("Buka di WhatsApp", link, **LINK_KW)
            else:
                st.caption("Pesan terlalu panjang untuk tautan langsung.")
        with c2:
            st.download_button("Unduh sebagai .txt", data=page, file_name=f"{file_stub}_{i}.txt",
                               mime="text/plain", key=f"{key_prefix}_dl_{i}", **BTN_KW)
        with st.expander("Edit manual sebelum dikirim"):
            st.text_area("Teks pesan", value=page, height=320, label_visibility="collapsed",
                         key=f"{key_prefix}_edit_{i}_{zlib.crc32(page.encode('utf-8'))}")

def cat_banner(cat, n, title=None, rule=None):
    if cat:
        m = CATEGORY_META[cat]
        color, remark = m['color'], m['remark']
        title, rule = cat, m['rule']
    else:
        color, remark = "#1E4FB5", None
    pill = f'<span class="chip {CATEGORY_META[cat]["slug"]}">{remark}</span>' if cat else ""
    render(f'<div class="cb" style="border-left-color:{color}">{pill}<b>{esc(title)}</b>'
           f'<span class="rule">{esc(rule)}</span><span class="cnt">{n} PIC</span></div>')

def render_wa_tab(broadcast_all, has_data, n_sources, nops_display, d_start, d_end, target_days, waktu_str, excluded_count):
    section_title("Generate Broadcast WhatsApp", "Template profesional, dipisah per kategori agar mudah dibaca tim.")
    if not has_data:
        note("warn", "<b>Belum ada data sumber.</b>")
        return
    if n_sources < N_SOURCES:
        note("warn", f"<b>Data belum lengkap ({n_sources} dari {N_SOURCES} sumber).</b>")
    if broadcast_all.empty:
        note("info", "Tidak ada PIC yang dapat ditampilkan pada area terpilih.")
        return

    counts = {c: int((broadcast_all['Kategori Produktivitas'] == c).sum()) for c in CATEGORY_ORDER}
    header = wa_header(nops_display, d_start, d_end, waktu_str, target_days)

    ctrl, view = st.columns([1, 2.4], gap="large")
    with ctrl:
        with panel():
            st.markdown("**Pengaturan pesan**")
            opt_tag = st.toggle("Tag nama PIC (@)", value=True, key="wa_opt_tag")
            opt_src = st.toggle("Rincian sumber tiket", value=True, key="wa_opt_src")
            opt_top3 = st.toggle("Top 3 prioritas", value=True, key="wa_opt_top3")
            opt_sort = st.radio("Susun daftar PIC", ["Terendah dulu", "Per NOP"], key="wa_opt_sort")
            exec_cats = st.multiselect("Kategori pada Ringkasan Eksekutif", options=CATEGORY_ORDER,
                                       default=["Zero", "Very Poor", "Poor"], key="wa_opt_cats")
            if excluded_count:
                st.caption(f"{excluded_count} PIC dikecualikan dari broadcast.")

    opts = dict(tag=opt_tag, src=opt_src, top3=opt_top3, group_nop=(opt_sort == "Per NOP"))
    with view:
        labels = ["Ringkasan Eksekutif"] + [f"{CATEGORY_META[c]['emoji']} {c} ({counts[c]})" for c in CATEGORY_ORDER]
        subtabs = st.tabs(labels)
        with subtabs[0]:
            cat_banner(None, len(broadcast_all), title="Ringkasan Eksekutif", rule="Gabungan kategori terpilih")
            pages = build_wa_executive(broadcast_all, exec_cats, opts, header, target_days)
            render_wa_pages(pages, "wa_exec", "WA_Ringkasan")

        for k, c in enumerate(CATEGORY_ORDER, 1):
            with subtabs[k]:
                cat_banner(c, counts[c])
                if counts[c] == 0:
                    note("info", f"Tidak ada PIC {c}.")
                else:
                    pages = build_wa_category(broadcast_all, c, opts, header, target_days)
                    render_wa_pages(pages, f"wa_{CATEGORY_META[c]['slug']}", f"WA_{c.replace(' ', '')}")

def build_excel(sheets):
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine='xlsxwriter') as writer:
        wb = writer.book
        hdr = wb.add_format({'bold': True, 'font_color': '#FFFFFF', 'bg_color': '#0B1F3A',
                             'valign': 'vcenter', 'border': 1, 'border_color': '#DDE3EC'})
        fmts = {c: wb.add_format({'bg_color': CATEGORY_META[c]['soft'], 'font_color': CATEGORY_META[c]['ink'], 'bold': True}) for c in CATEGORY_ORDER}
        text_map = {'Zero': 'Zero', 'Very Poor': 'Very Poor', 'Poor': 'Poor', 'Good': 'Good',
                    'URGENT': 'Zero', 'WARNING': 'Poor', 'ON TRACK': 'Good', 'Bad': 'Zero'}
        for name, df, is_matrix in sheets:
            df.to_excel(writer, index=False, sheet_name=name)
            ws = writer.sheets[name]
            ws.set_row(0, 22)
            ws.freeze_panes(1, 0)
            n = len(df)
            for j, col in enumerate(df.columns):
                ws.write(0, j, str(col), hdr)
                try:
                    mx = df[col].astype(str).str.len().max() if n else 0
                    mx = 0 if pd.isna(mx) else int(mx)
                except Exception:
                    mx = 10
                ws.set_column(j, j, min(max(len(str(col)), mx) + 3, 42))
                if n and col in ('Kategori Produktivitas', 'Remark'):
                    for val, cat in text_map.items():
                        ws.conditional_format(1, j, n, j, {'type': 'cell', 'criteria': '==', 'value': f'"{val}"', 'format': fmts[cat]})
                if n and is_matrix and col not in ('Nama PIC', 'Remark'):
                    rules = [('>=', 1, None, 'Good'), ('between', 0.2, 0.999999, 'Poor'),
                             ('between', 0.000001, 0.199999, 'Very Poor'), ('==', 0, None, 'Zero')]
                    for crit, v1, v2, cat in rules:
                        cfg = {'type': 'cell', 'criteria': crit, 'format': fmts[cat]}
                        if crit == 'between': cfg.update({'minimum': v1, 'maximum': v2})
                        else: cfg['value'] = v1
                        ws.conditional_format(1, j, n, j, cfg)
            if n: ws.autofilter(0, 0, n, len(df.columns) - 1)
    return out.getvalue()

CTRL_CELL = {
    tiara.SLA_LATE: 'Zero', tiara.SLA_SOON: 'Very Poor', tiara.SLA_OK: 'Good',
    'Kritis': 'Zero', 'Perlu dibina': 'Poor', 'Disiplin': 'Good', 'Belum ambil tiket': 'Zero',
}

def ctrl_cell_style(val):
    return cat_cell_style(CTRL_CELL.get(val)) if isinstance(val, str) else ''

def build_wa_queue(q, now, max_items):
    """Pesan pengingat: tiket belum diambil per grup, tiket yang sudah diambil per PIC."""
    title = "🛠️ *KONTROL PENGAMBILAN TIKET*"
    header = f"{title}\n⏰ *Posisi data:* {now:%d %b %Y - %H:%M} WIB\n🎫 *Perlu tindakan:* {len(q)} tiket\n{WA_LINE}\n\n"
    ask = {
        tiara.ACT_TAKE: "🚨 *BELUM DIAMBIL*\n_Mohon segera take over di aplikasi._",
        tiara.ACT_CHECKIN: "📍 *SUDAH TAKE OVER, BELUM CHECK-IN*\n_Mohon menuju site dan check-in saat tiba. Tanpa check-in tiket tidak dihitung KPI._",
        tiara.ACT_SUBMIT: "📤 *SUDAH CHECK-IN, BELUM SUBMIT*\n_Mohon lengkapi dan submit tiket._",
        tiara.ACT_CLOSE: "🔁 *SITE SUDAH UP, TIKET MASIH TERBUKA*\n_Mohon tiket dirapikan atau ditutup._",
    }
    shown, blocks = q.head(max_items), []
    for act in tiara.ACTIONS:
        part = shown[shown['Tindakan'] == act]
        if part.empty: continue
        pending = f"{ask[act]}\n\n"
        owner = part['PIC'].map(lambda n: "@" + str(n).replace(' ', ''), na_action='ignore').astype(object)
        group = part['Grup'].fillna('Tanpa grup').str.replace('FME-TRIPLEE:', '', regex=False)
        owner = owner.where(part['PIC'].notna(), group)
        for who, g in part.groupby(owner, sort=False):
            pending += f"👤 *{who}* ({len(g)} tiket)\n"
            for _, r in g.iterrows():
                sla = "tanpa SLA"
                if pd.notna(r['Sisa SLA (jam)']):
                    h = r['Sisa SLA (jam)']
                    sla = f"🔴 lewat SLA {abs(h):.0f} jam" if h < 0 else f"sisa SLA {h:.1f} jam"
                blocks.append(pending + f"• {r['Ticket ID']} | {r['Site ID']} {r['Site Name']} | {sla}\n")
                pending = ""
            pending = "\n"
    if len(q) > len(shown):
        blocks.append(f"\n_dan {len(q) - len(shown)} tiket lainnya, lihat dashboard._\n")
    return wa_paginate(header, blocks, title=title)

def render_control_tab(tickets, info, now, d_start, d_end, nops, master_df, excluded):
    section_title("Kontrol Pengambilan Tiket Lapangan",
                  f"Alur: tiket dibuat, take over, check-in, submit. Posisi data export {now:%d %b %Y %H:%M} WIB.")
    c1, c2, c3 = st.columns([1.2, 2, 1.2])
    srcs = c1.multiselect("Jenis tiket", tiara.TIARA_SOURCES, default=tiara.TIARA_SOURCES, key="ctrl_src")
    groups = c2.multiselect("Grup / cluster", sorted(tickets['Grup'].dropna().unique()), key="ctrl_grp",
                            placeholder="Semua grup")
    fast = c3.number_input("Batas submit terlalu cepat (menit)", 0.0, 60.0, 2.0, 1.0, key="ctrl_fast",
                           help="Submit secepat ini setelah check-in ditandai, karena check-in kemungkinan baru dilakukan saat akan submit.")

    t = tiara.add_control(tickets, now, fast)
    rules = t.attrs['aturan']
    if nops: t = t[t['NOP'].isin(nops)]
    if srcs: t = t[t['Source'].isin(srcs)]
    if groups: t = t[t['Grup'].isin(groups)]
    created = t['Dibuat']
    in_period = (created >= pd.Timestamp(d_start)) & (created < pd.Timestamp(d_end) + pd.Timedelta(days=1))
    # Tiket terbuka dari sebelum periode tetap tampil supaya tidak ada yang tercecer
    queue = tiara.action_queue(t[in_period | (created < pd.Timestamp(d_start))])
    t = t[in_period]
    if t.empty and queue.empty:
        note("info", "Tidak ada tiket Tiara pada filter dan periode ini.")
        return

    active = t[t['Status'].str.lower() != 'cancelled']
    n_taken = int(active['Diambil'].sum())
    n_checked = int((active['Diambil'] & active['Check In'].notna()).sum())
    todo = queue[queue['Tindakan'] != tiara.ACT_CLOSE]
    n_late = int((todo['Prioritas'] == tiara.SLA_LATE).sum())
    kpi_strip([
        ("Tiket Tiara", f"{len(active):,}", f"Di luar {len(t) - len(active):,} tiket cancelled"),
        ("Take over oleh lapangan", f"{n_taken:,}", f"{(n_taken / len(active) * 100 if len(active) else 0):.1f}% dari tiket"),
        ("Lanjut check-in", f"{n_checked:,}", f"{(n_checked / n_taken * 100 if n_taken else 0):.0f}% dari yang diambil"),
        ("Perlu tindakan sekarang", f"{len(todo):,}", f"{n_late:,} sudah lewat SLA"),
    ])
    n_sys = int((t['Check In'].notna() & t['PIC'].isna()).sum())
    if n_sys:
        note("warn", f"<b>{n_sys} check-in tidak punya nama PIC</b> karena Tiara mencatatnya atas nama akun sistem, sehingga belum "
                     "masuk KPI siapa pun. Unggah file SWFM lama di panel kiri (Arsip sebelum Tiara) untuk memulihkan namanya.")

    v_queue, v_pic, v_group, v_find, v_wa = st.tabs(
        [f"Antrean tindakan ({len(queue)})", "Disiplin PIC", "Per grup", "Temuan", "Pengingat WA"])

    with v_queue:
        f1, f2 = st.columns(2)
        acts = f1.multiselect("Tindakan", tiara.ACTIONS, default=tiara.ACTIONS[:3], key="ctrl_act")
        slas = f2.multiselect("Prioritas SLA", tiara.SLA_ORDER, default=tiara.SLA_ORDER, key="ctrl_sla")
        q = queue[queue['Tindakan'].isin(acts) & queue['Prioritas'].isin(slas)]
        cols = ['Prioritas', 'Tindakan', 'Ticket ID', 'Site ID', 'Site Name', 'Kelas Site', 'PIC', 'Grup', 'Status',
                'Dibuat', 'Take Over', 'Batas SLA', 'Sisa SLA (jam)', 'Umur (jam)']
        if q.empty: note("ok", "Tidak ada tiket yang menunggu tindakan pada filter ini.")
        else: show_df(style_cells(q[cols].style.format({'Sisa SLA (jam)': '{:.1f}', 'Umur (jam)': '{:.1f}'}, na_rep='-'),
                                  ctrl_cell_style, subset=['Prioritas']), hide_index=True)

    with v_pic:
        roster = master_df[master_df['NOP'].isin(t['NOP'].unique())]['Nama PIC'] if not groups else []
        pics = tiara.pic_discipline(t, roster)
        pics = pics[~pics['Nama PIC'].str.lower().apply(lambda x: any(ex in x for ex in excluded)).astype(bool)]
        pics['Terdaftar di Master'] = pics['Nama PIC'].isin(master_df['Nama PIC']).map({True: 'Ya', False: 'Tidak'})
        note("info", "Penilaian dari persentase check-in terhadap take over: <b>Disiplin</b> ≥ 80%, <b>Perlu dibina</b> 50-79%, "
                     "<b>Kritis</b> &lt; 50%. Respon adalah waktu sejak tiket dibuat sampai take over.")
        pics = pics.sort_values(['Take Over', '% Check In'], ascending=[False, True])
        fmt_p = {'% Check In': '{:.0f}%', 'Respon Median (menit)': '{:.0f}', 'TO ke Check In Median (jam)': '{:.1f}'}
        show_df(style_cells(pics.style.format(fmt_p, na_rep='-'), ctrl_cell_style, subset=['Penilaian']), hide_index=True)

    with v_group:
        grp = tiara.group_summary(t)
        st.caption("Tiket yang belum diambil belum punya PIC, jadi penanggung jawabnya adalah grup.")
        show_df(grp.style.format({'% Diambil': '{:.1f}%'}), hide_index=True)

    with v_find:
        finds = t[t['Temuan'] != '']
        summary = pd.DataFrame({'Temuan': rules, 'Jumlah Tiket': [int(finds['Temuan'].str.contains(r, regex=False).sum()) for r in rules]})
        show_df(summary, hide_index=True)
        pick = st.selectbox("Lihat rincian", ["Semua temuan"] + rules, key="ctrl_find")
        if pick != "Semua temuan": finds = finds[finds['Temuan'].str.contains(pick, regex=False)]
        show_df(finds[['Temuan', 'Ticket ID', 'Site ID', 'Site Name', 'PIC', 'Status', 'Dibuat', 'Take Over', 'Check In',
                       'Submit', 'Site Up', 'Check In ke Submit (menit)']], hide_index=True)
        st.caption(f"Kualitas file: {info['baris']:,} baris dibaca, {info['terulang']:,} baris terulang antar file, "
                   f"{info['duplikat']:,} baris dengan nomor iWFM ganda digabung, {info['tidak_valid']:,} baris ditolak karena nomor iWFM kosong atau tidak dikenal.")

    with v_wa:
        w1, w2, w3 = st.columns(3)
        wa_acts = w1.multiselect("Isi pesan", tiara.ACTIONS, default=tiara.ACTIONS[:3], key="ctrl_wa_act")
        wa_days = w2.number_input("Hanya tiket berumur maksimal (hari)", 1, 365, 7, key="ctrl_wa_days")
        wa_max = w3.number_input("Maksimal tiket dalam pesan", 5, 200, 30, key="ctrl_wa_max")
        wq = queue[queue['Tindakan'].isin(wa_acts) & (queue['Umur (jam)'] <= wa_days * 24)]
        if wq.empty: note("ok", "Tidak ada tiket yang perlu diingatkan pada pilihan ini.")
        else: render_wa_pages(build_wa_queue(wq, now, int(wa_max)), "wa_ctrl", "WA_Kontrol_Tiket")

    st.download_button("Download Kontrol Tiket (.xlsx)", key="ctrl_xlsx",
                       data=build_excel([("Antrean Tindakan", queue[cols + ['Temuan']], False), ("Disiplin PIC", pics, False),
                                         ("Per Grup", grp, False), ("Temuan", t[t['Temuan'] != ''][['Temuan'] + cols[2:12] + ['Check In', 'Submit']], False)]),
                       file_name=f"Kontrol_Tiket_{now:%Y%m%d_%H%M}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

def secret(name):
    try:
        return str(st.secrets.get(name, "") or "").strip()
    except Exception:       # secrets.toml belum ada
        return ""

@st.cache_data(ttl=60, show_spinner=False)
def load_team(url, key):
    return tim.Store(url, key).load()

@st.cache_resource
def last_team():
    """Daftar tim terakhir yang berhasil dibaca, dipakai bila database sedang tidak bisa dihubungi."""
    return {}

def team_label(m):
    return f"{m['nama']} · {m['nop']}" + ("" if m['aktif'] else " (nonaktif)")

def render_team_tab(members, version, store, problem, excluded):
    section_title("Kelola Tim", "Ubah nama, ganti orang, atau tambah anggota tanpa memperbarui file Excel.")
    if st.session_state.get('team_msg'):
        for kind, text in st.session_state.pop('team_msg'): note(kind, text)
    active = [m for m in members if m['aktif']]
    kpi_strip([
        ("Anggota aktif", f"{len(active):,}", "Dihitung dalam KPI"),
        ("NOP", f"{len({m['nop'] for m in active}):,}", "Dengan anggota aktif"),
        ("Nonaktif", f"{len(members) - len(active):,}", "Tidak dihitung dalam KPI"),
        ("Sumber daftar", "Aplikasi" if version else "Excel", f"Versi {version}" if version else file_master_name),
    ])

    pin = secret('PIN_ADMIN')
    if store is None or len(pin) < 6:
        note("warn", "<b>Perubahan belum bisa disimpan.</b> Isi <b>SUPABASE_URL</b>, <b>SUPABASE_KEY</b>, dan <b>PIN_ADMIN</b> "
                     "(minimal 6 karakter) di Streamlit, menu Settings, bagian Secrets.")
    elif problem:
        note("crit", f"<b>Perubahan sementara dikunci</b> karena {esc(problem)}. Coba muat ulang halaman ini.")
    elif not st.session_state.get('team_admin'):
        with st.form("team_pin"):
            typed = st.text_input("PIN admin", type="password", help="Diperlukan untuk mengubah daftar tim.")
            if st.form_submit_button("Buka menu perubahan", type="primary"):
                if hmac.compare_digest(typed.strip().encode(), pin.encode()):
                    st.session_state['team_admin'] = True
                    st.rerun()
                time.sleep(1)
                st.error("PIN salah.")
    else:
        render_team_forms(members, version, store, excluded)

    find = st.text_input("Cari anggota", key="team_find", placeholder="Nama, nama lama, atau NOP")
    table = pd.DataFrame([{'Nama PIC': m['nama'], 'NOP': m['nop'], 'Role': m['role'],
                           'Status': 'Aktif' if m['aktif'] else 'Nonaktif', 'Nama Lama di Tiket': ', '.join(m['nama_lama'])}
                          for m in members], columns=['Nama PIC', 'NOP', 'Role', 'Status', 'Nama Lama di Tiket'])
    table = table.sort_values(['NOP', 'Nama PIC'])
    shown = table
    if find.strip():
        shown = table[table.apply(lambda r: find.strip().lower() in ' '.join(r).lower(), axis=1).astype(bool)]
    show_df(shown, hide_index=True)
    st.download_button("Download Daftar Tim (.xlsx)", data=build_excel([("Daftar Tim", table, False)]), key="team_xlsx",
                       file_name="Daftar_Tim.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

def pin_form(key, pin, label="PIN admin", button="Buka"):
    with st.form(key):
        typed = st.text_input(label, type="password", help="Sama dengan PIN pada menu Kelola Tim.")
        if st.form_submit_button(button, type="primary"):
            if hmac.compare_digest(typed.strip().encode(), pin.encode()):
                st.session_state['team_admin'] = True
                st.rerun()
            time.sleep(1)
            st.error("PIN salah.")

def copy_to_sheet(store):
    """Salin tiket FME ke Google Sheet. Gagal menyalin tidak membatalkan penyimpanan."""
    if not secret('GCP_JSON'):
        return "<br>Google Sheet belum diperbarui karena <b>GCP_JSON</b> belum diisi di Secrets."
    try:
        with st.spinner("Menyalin ke Google Sheet..."):
            baru, ubah = salinan.tulis(salinan.buka(secret('GCP_JSON'), salinan.SHEET), store, datetime.now(WIB).date())
    except (salinan.SalinanError, arsip.ArsipError) as e:
        return f"<br><b>Google Sheet belum diperbarui</b> karena {esc(e)}. Tiket tetap aman tersimpan; tekan simpan lagi setelah diperbaiki."
    return f"<br>Tab <b>{salinan.TAB}</b> diperbarui: {baru:,} tiket FME baru dan {ubah:,} tiket diperbarui."

@st.cache_data(ttl=300, show_spinner="Memuat tiket tersimpan...")
def load_archive(url, key, start, end):
    return arsip.Store(url, key).tiket(start, end)

def render_archive_tab(frames, pm_files, url, key):
    section_title("Simpan ke SiRapi", "Tiket yang disimpan di sini dibandingkan dengan request dana pada halaman Analisa Tiket di SiRapi.")
    if st.session_state.get('arsip_msg'): note("ok", st.session_state.pop('arsip_msg'))
    pin = secret('PIN_ADMIN')
    if not (url and key) or len(pin) < 6:
        note("warn", "<b>Belum bisa menyimpan.</b> Isi <b>SUPABASE_URL</b>, <b>SUPABASE_KEY</b>, dan <b>PIN_ADMIN</b> "
                     "(minimal 6 karakter) di Streamlit, menu Settings, bagian Secrets.")
        return
    if not st.session_state.get('team_admin'):
        pin_form("arsip_pin", pin)
        return

    store = arsip.Store(url, key)
    try:
        riwayat = store.riwayat()
        last = {}
        for x in riwayat: last.setdefault(x['sumber'], pd.Timestamp(x['posisi_data']))
        text = ", ".join(f"{k} {v:%d/%m/%Y %H:%M}" for k, v in sorted(last.items()))
        note("info", f"<b>Data terakhir yang tersimpan:</b> {esc(text)}." if text else "Belum ada tiket yang tersimpan.")
    except arsip.ArsipError as e:
        note("crit", f"<b>Penyimpanan belum siap</b> karena {esc(e)}.")
        return
    st.link_button("Buka catatan tiket FME (Google Sheet)", salinan.SHEET)
    if not frames and not pm_files:
        note("info", "Unggah export Tiara, PM Site, atau PM Genset pada panel kiri, lalu simpan di sini.")
        return
    st.caption(f"Siap disimpan: {len(frames)} export Tiara dan {len(pm_files)} file PM. Semua status tiket dan semua NOP ikut disimpan.")
    st.caption("Menarik ulang dari tanggal 1 aman: tiket yang sudah tersimpan diperbarui, tidak digandakan. "
               "Pada tarikan pertama bulan baru, mulai dari tanggal 1 bulan sebelumnya supaya tiket akhir bulan ikut selesai.")
    if not st.button("Simpan tiket", type="primary", key="arsip_save"): return
    try:
        with st.spinner("Menyimpan tiket..."):
            tickets, uploads = arsip.dari_tiara(frames)
            for f in pm_files:
                a, b = arsip.dari_pm(f.getvalue(), f.name, datetime.now(WIB).replace(tzinfo=None))
                tickets, uploads = tickets + a, uploads + b
            hasil = arsip.ringkas(tickets, store.pembanding(tickets))
            store.simpan(tickets, uploads)
            load_archive.clear()
    except arsip.ArsipError as e:
        st.error(f"Belum tersimpan: {e}. Perbaiki lalu tekan simpan sekali lagi; tiket tidak akan dobel.")
        return
    msg = (f"<b>Tersimpan.</b> {hasil['baru']:,} tiket baru, {hasil['berubah']:,} tiket diperbarui, dan {hasil['tetap']:,} tiket "
           "sama seperti sebelumnya. Data ini sudah bisa dibaca SiRapi.")
    if hasil['usang']: msg += f" {hasil['usang']:,} tiket dilewati karena data yang tersimpan lebih baru."
    for sumber, nop, dari, ke in arsip.celah(uploads, riwayat):
        msg += (f"<br><b>Ada tanggal terlewat</b> pada {esc(sumber)} {esc(nop)}: tarikan sebelumnya {dari:%d/%m/%Y %H:%M}, tarikan ini mulai "
                f"{ke:%d/%m/%Y}. Tarik ulang mulai {dari.replace(day=1):%d/%m/%Y} supaya tidak ada tiket yang hilang.")
    st.session_state['arsip_msg'] = msg + copy_to_sheet(store)
    st.rerun()

def render_team_forms(members, version, store, excluded):
    def save(change, text, names=()):
        try:
            store.save(version, change(), text)
        except tim.TimError as e:
            st.error(str(e))
            return
        except tim.ConflictError:
            load_team.clear()
            st.error("Daftar tim baru saja diubah orang lain. Muat ulang halaman, lalu ulangi perubahan Anda.")
            return
        except tim.StoreError as e:
            st.error(f"Belum tersimpan: {e}.")
            return
        load_team.clear()
        msg = [("ok", f"<b>Tersimpan.</b> {esc(text)}")]
        hidden = [n for n in map(tim.clean_name, names) if any(ex in n.lower() for ex in excluded)]
        if hidden:
            msg.append(("warn", f"<b>{esc(', '.join(hidden))}</b> tidak akan tampil di KPI karena termasuk nama yang dikecualikan aplikasi."))
        st.session_state['team_msg'] = msg
        st.rerun()

    nops = sorted({m['nop'] for m in members})
    roles = sorted({m['role'] for m in members if m['role']})
    new_nop = "+ NOP baru"
    t_edit, t_add = st.tabs(["Ubah atau ganti anggota", "Tambah anggota"])

    with t_edit:
        order = sorted(range(len(members)), key=lambda i: (not members[i]['aktif'], members[i]['nama']))
        idx = st.selectbox("Pilih anggota", order, index=None, format_func=lambda i: team_label(members[i]),
                           placeholder="Ketik nama untuk mencari", key=f"team_pick_{version}")
        if idx is not None:
            m = members[idx]
            fix, swap = "Orang yang sama, datanya diperbaiki", "Diganti orang baru"
            mode = st.radio("Jenis perubahan", [fix, swap], horizontal=True, key=f"team_mode_{version}_{idx}") if m['aktif'] else fix
            st.caption("Tiket dengan nama lama tetap dihitung untuk nama yang baru." if mode == fix else
                       "Orang lama menjadi nonaktif. Tiketnya tidak dipindahkan ke orang baru dan tidak lagi dihitung dalam KPI.")
            with st.form(f"team_edit_{version}_{idx}_{mode == fix}"):
                nama = st.text_input("Nama" if mode == fix else "Nama orang baru", value=m['nama'] if mode == fix else "")
                c1, c2 = st.columns(2)
                role_opts = [""] + roles
                role = c1.selectbox("Role", role_opts, index=role_opts.index(m['role']))
                if mode == fix:
                    nop = c2.selectbox("NOP", nops, index=nops.index(m['nop']))
                    aktif = st.checkbox("Aktif (dihitung dalam KPI)", value=m['aktif'])
                else:
                    c2.text_input("NOP", value=m['nop'], disabled=True)
                if st.form_submit_button("Simpan perubahan", type="primary"):
                    new = tim.clean_name(nama)
                    if mode == fix:
                        save(lambda: tim.edit(members, idx, nama, nop, role, aktif),
                             f"{team_label(m)} menjadi {team_label(dict(nama=new, nop=nop, aktif=aktif))}.", [nama])
                    else:
                        save(lambda: tim.replace(members, idx, nama, role), f"{team_label(m)} diganti {new}.", [nama])

    with t_add:
        nop_pick = st.selectbox("NOP", nops + [new_nop], index=None, placeholder="Pilih NOP", key=f"team_nop_{version}")
        with st.form(f"team_add_{version}"):
            typed_nop = st.text_input("Nama NOP baru", placeholder="Contoh: NOP Balikpapan") if nop_pick == new_nop else ""
            text = st.text_area("Nama anggota (satu nama per baris)", height=120)
            role = st.selectbox("Role", [""] + roles)
            if st.form_submit_button("Tambah ke tim", type="primary"):
                nop = (format_nop(typed_nop) if typed_nop.strip() else "") if nop_pick == new_nop else (nop_pick or "")
                names = [n for n in map(tim.clean_name, text.splitlines()) if n]
                save(lambda: tim.add(members, names, nop, role), f"Ditambahkan ke {nop}: {', '.join(names)}.", names)

master_pic_df = pd.DataFrame(columns=['Nama PIC', 'NOP'])
file_master_name = "nama pic_2.xlsx"
excluded_from_all = ['okta pradika', 'harminto', 'armadi', 'muhamad rayhan']
master_notices = []
team_members, team_version, team_problem = [], 0, None

actual_master_file = None
for f in os.listdir():
    if f.lower() == file_master_name.lower():
        actual_master_file = f
        break

if actual_master_file:
    try:
        df_master_pic = pd.read_excel(actual_master_file)
        name_col = df_master_pic.columns[0]
        for col in df_master_pic.columns:
            if 'nama' in str(col).lower() or 'pic' in str(col).lower():
                name_col = col
                break
        nop_col = df_master_pic.columns[1] if len(df_master_pic.columns) > 1 else None
        for col in df_master_pic.columns:
            if 'nop' in str(col).lower():
                nop_col = col
                break
        role_col = next((c for c in df_master_pic.columns if str(c).strip().lower() == 'role'), None)
        df_master_pic = df_master_pic.dropna(subset=[name_col])
        seen = set()
        for _, r in df_master_pic.iterrows():
            nama = normalize_name(r[name_col])
            nop = format_nop(r[nop_col]) if nop_col is not None else 'Tidak Terdeteksi'
            role = str(r[role_col]).strip() if role_col is not None and pd.notna(r[role_col]) else ''
            if (nama, nop) not in seen:
                seen.add((nama, nop))
                team_members.append(tim.member(nama, nop, role))
    except Exception as e:
        master_notices.append(("warn", f"Gagal memproses file <b>{esc(file_master_name)}</b>: {esc(e)}"))
else:
    master_notices.append(("crit", f"File <b>{esc(file_master_name)}</b> tidak ditemukan di sistem."))

# Daftar tim yang disimpan lewat menu Kelola Tim menggantikan Excel; Excel hanya daftar awal
sb_url, sb_key = secret('SUPABASE_URL'), secret('SUPABASE_KEY')
team_store = tim.Store(sb_url, sb_key) if sb_url and sb_key else None
if team_store:
    try:
        last_team()['data'] = load_team(sb_url, sb_key)
    except tim.StoreError as e:
        team_problem = str(e)
        used = "daftar tim terakhir yang terbaca" if last_team().get('data') else "daftar dari Excel, yang mungkin belum memuat perubahan terbaru"
        master_notices.append(("crit", f"<b>Daftar tim tidak terbaca</b> karena {esc(team_problem)}. Dashboard memakai {used}."))
    team_version, saved_members = last_team().get('data', (0, None))
    if saved_members is not None:
        team_members = saved_members

# 1 nama boleh terdaftar di banyak NOP sehingga tampil sebagai baris terpisah
master_pic_df = pd.DataFrame([(m['nama'], m['nop']) for m in team_members if m['aktif']], columns=['Nama PIC', 'NOP'])
master_pic_df = master_pic_df[~master_pic_df['Nama PIC'].str.lower().apply(lambda x: any(ex in x for ex in excluded_from_all)).astype(bool)]
resolve_name = tim.resolver(team_members)

hero_slot = st.container()
notice_slot = st.container()

with st.sidebar:
    render('<div class="sb-title" style="margin-top:4px">Sumber Data</div><div class="sb-hint">Unggah semua export Tiara sekaligus (BPS, TS, FNA), langsung CSV asli tanpa diubah ke Excel. Jenis tiket dikenali dari kolom iWFM Ticket Number.</div>')
    render(f'<div class="sb-ref">Daftar tim: <b>{"menu Kelola Tim" if team_version else esc(file_master_name)}</b>, {len(master_pic_df)} anggota aktif.</div>')
    files_tiara = st.file_uploader("1. Export Tiara (BPS, TS, FNA)", type=['csv', 'xlsx', 'xls'], accept_multiple_files=True)
    files_pms = st.file_uploader("2. PM Site (PMS)", type=['csv', 'xlsx', 'xls'], accept_multiple_files=True)
    files_pmg = st.file_uploader("3. PM Genset (PMG)", type=['csv', 'xlsx', 'xls'], accept_multiple_files=True)
    file_combat = st.file_uploader("4. Data Site Combat/Tower (Inspeksi Khusus)", type=['csv', 'xlsx', 'xls'])
    with st.expander("Arsip sebelum Tiara (opsional)"):
        st.caption("Untuk bulan lama, atau untuk memulihkan nama PIC pada tiket lama yang di Tiara tercatat atas nama SWFM - System.")
        file_swfm = st.file_uploader("Ticket SWFM lama (TS & BPS)", type=['csv', 'xlsx', 'xls'])
        file_fna = st.file_uploader("Export FNA lama", type=['csv', 'xlsx', 'xls'])
    readiness_slot = st.container()
    render('<div class="sb-title">Rentang Waktu</div>')
    wib_now = datetime.now(WIB)
    today = wib_now.date()
    first_day = today.replace(day=1)
    date_range = st.date_input("Rentang Waktu Tiket", value=(first_day, today))
    date_incomplete = False
    if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
        d_start, d_end = date_range
    else:
        d_start = d_end = date_range[0] if isinstance(date_range, (tuple, list)) and len(date_range) else date_range
        date_incomplete = True
    target_days = (d_end - d_start).days + 1
    if date_incomplete:
        st.warning("Pilih tanggal akhir.")
    render(f'<div class="tgt">Target hari evaluasi: <b>{target_days} hari</b><br>Rasio aman ≥ 1.0 berarti minimal {target_days} tiket per PIC.</div>')

uploaded_frames = []
for f in files_tiara or []:
    try:
        uploaded_frames.append(read_tiara_cached(f.getvalue(), f.name))
        n_bad = uploaded_frames[-1].attrs.get('baris_rusak', 0)
        if n_bad:
            master_notices.append(("warn", f"<b>{n_bad} baris</b> pada {esc(f.name)} dilewati karena jumlah kolomnya tidak sesuai."))
    except Exception as e:
        master_notices.append(("crit", f"File <b>{esc(f.name)}</b> tidak terbaca sebagai export Tiara: {esc(e)}"))

# Tiket tersimpan digabung dengan unggahan. Satu nomor tetap dihitung sekali dan data tarikan terbaru yang dipakai.
saved_rows = []
if sb_url and sb_key and len(secret('PIN_ADMIN')) >= 6 and not st.session_state.get('team_admin'):
    with st.sidebar, st.expander("Buka tiket tersimpan"):
        st.caption("Isi PIN untuk memakai tiket yang sudah disimpan, tanpa mengunggah ulang.")
        pin_form("saved_pin", secret('PIN_ADMIN'), "PIN", "Buka data")
if sb_url and sb_key and st.session_state.get('team_admin'):
    with st.sidebar:
        use_saved = st.toggle("Pakai tiket tersimpan", value=True, help="Dashboard dihitung dari tiket yang pernah disimpan, tanpa mengunggah ulang.")
    if use_saved:
        try:
            saved_rows = load_archive(sb_url, sb_key, d_start, d_end)
        except arsip.ArsipError as e:
            master_notices.append(("warn", f"<b>Tiket tersimpan belum terbaca</b> karena {esc(e)}. Dashboard memakai file yang diunggah saja."))
saved_tiara, saved_pm = arsip.ke_tiara(saved_rows), arsip.ke_pm(saved_rows)
tiara_frames = uploaded_frames + ([saved_tiara] if len(saved_tiara) else [])

swfm_old = process_swfm_file(file_swfm.getvalue()) if file_swfm else pd.DataFrame()
df_tiara, tiara_info, tiara_now = pd.DataFrame(), {}, None
if tiara_frames:
    df_tiara, tiara_info = tiara.combine(tiara_frames)
    tiara_now = max(f['Snapshot'].max() for f in tiara_frames)
    df_tiara['NOP'] = df_tiara['NOP'].apply(format_nop)
    if not swfm_old.empty:
        # Tiket lama yang di Tiara atas nama akun sistem: ambil nama PIC dari arsip SWFM bernomor tiket sama
        old_pic = swfm_old.dropna(subset=['Nama PIC']).assign(k=lambda d: d['Ticket ID'].astype(str).str.strip().str.upper())
        old_pic = old_pic.drop_duplicates('k').set_index('k')['Nama PIC']
        df_tiara['PIC'] = df_tiara['PIC'].fillna(df_tiara['Ticket ID'].map(old_pic))
    df_tiara['PIC'] = df_tiara['PIC'].map(normalize_name, na_action='ignore')

src_frames = {}
if not df_tiara.empty:
    kpi_tiara = tiara.kpi_rows(df_tiara)
    for src in tiara.TIARA_SOURCES:
        if (df_tiara['Source'] == src).any():
            src_frames[f'{src} (Tiara)'] = kpi_tiara[kpi_tiara['Source'] == src]
pm_saved = {src: [g] for src, g in saved_pm.groupby('Source')} if len(saved_pm) else {}
for pm in (read_pm(files_pms, 'PMS'), read_pm(files_pmg, 'PMG'), pm_saved):
    for src, parts in pm.items():
        label = maintenance.SOURCES[src]
        src_frames[label] = pd.concat([src_frames[label], *parts] if label in src_frames else parts, ignore_index=True)
if file_swfm: src_frames['Arsip SWFM'] = swfm_old
if file_fna: src_frames['Arsip FNA'] = process_fna_file(file_fna.getvalue())

n_sources = sum(label in src_frames for label in SOURCE_LABELS)
# Tanggal tiap sumber diseragamkan dulu; format campuran bisa membuat tanggal hilang saat digabung
valid_frames = [d.assign(**{'Tanggal Utama': tiara.parse_times(d['Tanggal Utama'])[0]})
                for d in src_frames.values() if d is not None and not d.empty]
has_data = len(valid_frames) > 0

with readiness_slot:
    rows = ""
    for label in SOURCE_LABELS + [k for k in src_frames if k not in SOURCE_LABELS]:
        d = src_frames.get(label)
        if d is None: rows += f'<div class="rd"><i></i><span>{label}</span><em>Belum ada</em></div>'
        elif d.empty: rows += f'<div class="rd"><i class="warn"></i><span>{label}</span><em>0 baris valid</em></div>'
        else: rows += f'<div class="rd"><i class="on"></i><span>{label}</span><em>{len(d):,} baris valid</em></div>'
    render(f'<div class="sb-title">Kesiapan Data</div>{rows}')

if not has_data:
    df_raw = pd.DataFrame(columns=RAW_COLS + ['NOP'])
    df_raw['Tanggal Utama'] = pd.to_datetime(df_raw['Tanggal Utama'], errors='coerce')
else:
    df_raw = pd.concat(valid_frames, ignore_index=True)
    if 'NOP Tiket' not in df_raw.columns: df_raw['NOP Tiket'] = None
    # Tiket yang sama di beberapa file atau di arsip lama dihitung sekali; baris Tiara didahulukan
    ticket_key = df_raw['Ticket ID'].astype(str).str.strip().str.upper()
    df_raw = df_raw[~(df_raw['Ticket ID'].notna() & ticket_key.duplicated())]
    df_raw['Tanggal Utama'] = pd.to_datetime(df_raw['Tanggal Utama'], errors='coerce')
    df_raw = df_raw.dropna(subset=['Nama PIC'])
    df_raw['Nama PIC'] = df_raw['Nama PIC'].apply(normalize_name)
    df_raw['Nama Asli Tarikan'] = df_raw['Nama PIC']  # Backup nama asli untuk fitur log

# Nama lama dari menu Kelola Tim diganti ke nama terbaru sebelum pencocokan otomatis
if not df_tiara.empty:
    df_tiara['PIC'] = [n if pd.isna(n) else (resolve_name(n, nop) or n) for n, nop in zip(df_tiara['PIC'], df_tiara['NOP'])]
if has_data:
    ticket_nop = df_raw['NOP Tiket'].map(format_nop)
    resolved = pd.Series([resolve_name(n, nop) for n, nop in zip(df_raw['Nama PIC'], ticket_nop)], index=df_raw.index, dtype='object')
    # Orang nonaktif yang namanya masih dipakai orang lain di NOP berbeda: tiketnya jangan pindah ke orang itu
    moved = resolved.isna() & df_raw['Nama PIC'].isin(master_pic_df['Nama PIC'])
    df_raw['Nama PIC'] = resolved.fillna(df_raw['Nama PIC'])
    df_raw = df_raw[~moved]
retired = tim.retired_names(team_members)

# === FITUR TRACKING & VALIDASI NAMA (AUTO-MAP & MANUAL OVERRIDE) ===
ticket_pics = df_raw[['Nama PIC', 'NOP Tiket']].set_axis(['PIC', 'NOP'], axis=1).dropna()
ticket_pics['NOP'] = ticket_pics['NOP'].map(format_nop)
if not df_tiara.empty: ticket_pics = pd.concat([df_tiara[['PIC', 'NOP']].dropna(), ticket_pics])
ticket_pics = ticket_pics[ticket_pics['NOP'] != 'Tidak Terdeteksi'].drop_duplicates()
if not master_pic_df.empty:
    valid_master_names = master_pic_df['Nama PIC'].tolist()
    ticket_nops = ticket_pics.groupby('PIC')['NOP'].agg(set).to_dict()
    raw_names_unique = list(dict.fromkeys(df_raw['Nama PIC'].tolist() + list(ticket_nops)))
    unmatched_names = [n for n in raw_names_unique if n not in valid_master_names]

    if 'name_overrides' not in st.session_state:
        st.session_state['name_overrides'] = {}

    mapping_data = []
    for un in unmatched_names:
        if st.session_state['name_overrides'].get(un) in valid_master_names:
            mapped = st.session_state['name_overrides'][un]
            status = "Manual Edit"
        elif un in retired:
            mapped, status = None, "Nonaktif"
        else:
            # Nama yang NOP tiketnya diketahui hanya dicocokkan ke master pada NOP tiketnya, agar tidak salah orang antar area
            candidates = valid_master_names
            if un in ticket_nops:
                candidates = master_pic_df.loc[master_pic_df['NOP'].isin(ticket_nops[un]), 'Nama PIC'].tolist()
            matches = difflib.get_close_matches(un, candidates, n=1, cutoff=0.7)
            mapped = matches[0] if matches else None
            if not mapped and un.split() and un not in ticket_nops:
                un_first = un.split()[0].lower()
                for vmn in valid_master_names:
                    if vmn.split()[0].lower() == un_first:
                        mapped = vmn
                        break
            status = "Auto-Mapped" if mapped else "Unmapped"

        mapping_data.append({
            "Nama Tarikan (Asli)": un,
            "Nama di Master Data": mapped if mapped else None,
            "Status": status
        })

    st.session_state['mapping_df'] = pd.DataFrame(mapping_data)
    apply_map = {r['Nama Tarikan (Asli)']: r['Nama di Master Data'] for r in mapping_data if r['Nama di Master Data']}
    if apply_map:
        df_raw['Nama PIC'] = df_raw['Nama PIC'].replace(apply_map)
        if not df_tiara.empty:
            df_tiara['PIC'] = df_tiara['PIC'].replace(apply_map)

    if has_data:
        df_raw['_row'] = range(len(df_raw))
        df_raw = pd.merge(df_raw, master_pic_df[['Nama PIC', 'NOP']], on='Nama PIC', how='inner')
        # Nama yang terdaftar di >1 NOP: pakai NOP tiketnya bila diketahui, supaya tiket tidak terhitung ganda
        same_nop = df_raw['NOP'] == df_raw['NOP Tiket'].map(format_nop)
        has_same = same_nop.groupby(df_raw['_row']).transform('any').astype(bool)
        df_raw = df_raw[same_nop | ~has_same].drop(columns='_row').reset_index(drop=True)
elif has_data:
    df_raw['NOP'] = 'Tidak Terdeteksi'

master_all_df = master_pic_df.copy()
selected_nops = []
available_nops = []
if not master_pic_df.empty:
    with st.sidebar:
        render('<div class="sb-title">Filter Area (NOP)</div>')
        # Ekstrak NOP individual untuk pilihan di filter
        all_nops = set()
        for nop_str in master_pic_df['NOP']:
            for n in nop_str.split(' & '):
                all_nops.add(n.strip())
        available_nops = sorted(list(all_nops))
        
        selected_nops = st.multiselect("Pilih NOP yang ingin ditampilkan", options=available_nops, default=available_nops)
        if selected_nops:
            # Gunakan regex atau pengecekan string untuk memfilter NOP gabungan
            mask_master = master_pic_df['NOP'].apply(lambda x: any(n in x for n in selected_nops))
            master_pic_df = master_pic_df[mask_master]
            
            # astype(bool): tanpa data, hasil apply bertipe object dan pandas menganggapnya nama kolom
            mask_raw = df_raw['NOP'].apply(lambda x: any(n in x for n in selected_nops)).astype(bool)
            df_raw = df_raw[mask_raw]
        render('<div class="sb-title">Filter Kategori</div>')
        kategori_options = ["Good", "Poor", "Very Poor", "Zero"]
        kategori_filter = st.multiselect("Filter Kategori", options=kategori_options, default=kategori_options, label_visibility="collapsed")
else:
    kategori_filter = []

with hero_slot:
    render_hero(fmt_period(d_start, d_end), target_days, describe_nops(selected_nops, available_nops, 3), n_sources)
with notice_slot:
    for kind, text in master_notices:
        note(kind, text)

# --- TABS LAYOUT TERBARU (TAB 6 DITAMBAHKAN UNTUK INSPEKSI TOWER) ---
tab1, tab_ctrl, tab2, tab3, tab4, tab5, tab_team, tab_arsip, tab6 = st.tabs(["Analisa Rentang Waktu", "Kontrol Tiket Lapangan", "Matriks Performa Bulanan", "WA Broadcast", "Raw Data & Export", "Validasi Nama PIC", "Kelola Tim", "Simpan ke SiRapi", "Inspeksi Tower (Combat)"])

with tab_ctrl:
    if df_tiara.empty:
        note("info", "<b>Belum ada export Tiara.</b> Unggah file BPS, TS, dan FNA pada panel kiri untuk mengontrol pengambilan tiket.")
    else:
        render_control_tab(df_tiara, tiara_info, tiara_now, d_start, d_end, selected_nops, master_all_df, excluded_from_all)

with tab_team:
    render_team_tab(team_members, team_version, team_store, team_problem, excluded_from_all)

with tab_arsip:
    render_archive_tab(uploaded_frames, [*(files_pms or []), *(files_pmg or [])], sb_url, sb_key)

matrix_display = pd.DataFrame()
df_master = pd.DataFrame()

if not df_raw.empty or (not master_pic_df.empty and selected_nops):
    start_date = pd.to_datetime(d_start)
    end_date = pd.to_datetime(d_end).replace(hour=23, minute=59, second=59)
    df_filtered_date = df_raw[(df_raw['Tanggal Utama'] >= start_date) & (df_raw['Tanggal Utama'] <= end_date)]

    if not df_filtered_date.empty:
        # PERBAIKAN: Pivot berdasar Nama PIC dan NOP agar tiket terpisah untuk orang yang punya >1 NOP
        breakdown = pd.pivot_table(df_filtered_date, index=['Nama PIC', 'NOP'], columns='Source', values='Ticket ID', aggfunc='count', fill_value=0).reset_index()
        breakdown.columns.name = None
    else:
        breakdown = pd.DataFrame(columns=['Nama PIC', 'NOP'])

    for col in SOURCE_COLS:
        if col not in breakdown.columns: breakdown[col] = 0

    breakdown = breakdown[['Nama PIC', 'NOP'] + SOURCE_COLS]

    if not master_pic_df.empty:
        # Left join menggunakan KEDUA kolom agar nama yang sama tapi NOP beda tidak tergabung/duplicate lagi
        breakdown = pd.merge(master_pic_df[['Nama PIC', 'NOP']], breakdown, on=['Nama PIC', 'NOP'], how='left').fillna(0)
    else:
        all_pics = df_raw[['Nama PIC', 'NOP']].drop_duplicates()
        breakdown = pd.merge(all_pics, breakdown, on=['Nama PIC', 'NOP'], how='left').fillna(0)
        if 'NOP' not in breakdown.columns:
            breakdown['NOP'] = 'Tidak Terdeteksi'

    breakdown[SOURCE_COLS] = breakdown[SOURCE_COLS].astype(int)
    breakdown['Total Tiket'] = breakdown[SOURCE_COLS].sum(axis=1)
    breakdown['Ratio'] = breakdown['Total Tiket'].apply(lambda x: calculate_ratio(x, target_days))
    breakdown['Kategori Produktivitas'] = breakdown['Ratio'].apply(get_productivity_category)
    breakdown['Sisa Target'] = breakdown['Total Tiket'].apply(lambda x: target_days - x if x < target_days else 0)
    breakdown['Remark'] = breakdown['Kategori Produktivitas'].map(lambda c: CATEGORY_META[c]['remark'])

    df_master = breakdown.copy()
    if kategori_filter:
        df_master = df_master[df_master['Kategori Produktivitas'].isin(kategori_filter)]

    with tab1:
        if not has_data: note("warn", "<b>Belum ada data sumber.</b>")
        elif n_sources < N_SOURCES: note("warn", f"<b>Data belum lengkap ({n_sources} dari {N_SOURCES} sumber).</b>")

        total_pic = len(breakdown)
        total_tiket = int(breakdown['Total Tiket'].sum())
        counts_all = {c: int((breakdown['Kategori Produktivitas'] == c).sum()) for c in CATEGORY_ORDER}
        compliance = (counts_all['Good'] / total_pic * 100) if total_pic else 0
        gap_total = int(breakdown['Sisa Target'].sum())

        kpi_strip([
            ("Total PIC Aktif", f"{total_pic:,}", "Pada area (NOP) terpilih"),
            ("Total Tiket", f"{total_tiket:,}", f"Rata-rata {(total_tiket / total_pic if total_pic else 0):.1f} tiket per PIC"),
            ("Compliance Rate", f"{compliance:.0f}%", f"{counts_all['Good']} PIC berstatus Good"),
            ("Kekurangan Tiket", f"{gap_total:,}", f"Terhadap target {target_days} hari per PIC"),
        ])
        health_bar(counts_all, total_pic)

        insight = build_insight(breakdown, target_days)
        if insight and has_data: note(insight[0], "<b>Ringkasan eksekutif.</b> " + insight[1])

        if not master_pic_df.empty:
            st.caption("Master mapping aktif & Auto-Validasi Nama PIC bekerja di latar belakang (cek Tab Validasi).")

        # --- JUDUL & TOMBOL DOWNLOAD EXCEL KHUSUS TABEL SUMMARY ---
        col_title, col_dl = st.columns([3, 1], gap="small")
        with col_title:
            section_title(f"Rincian Perolehan Tiket per PIC (Target: {target_days} Hari)")
            
        if df_master.empty:
            note("info", "Tidak ada PIC pada kategori yang dipilih.")
        else:
            table_cols = ['Nama PIC', 'NOP'] + SOURCE_COLS + ['Total Tiket', 'Ratio', 'Sisa Target', 'Kategori Produktivitas', 'Remark']
            df_summary_sorted = df_master.sort_values(['Ratio', 'Total Tiket', 'Nama PIC'])[table_cols]
            
            with col_dl:
                st.markdown("<div style='margin-top: 25px;'></div>", unsafe_allow_html=True)
                # Buat file Excel di memori untuk tabel summary
                output_summary = io.BytesIO()
                with pd.ExcelWriter(output_summary, engine='xlsxwriter') as writer:
                    df_summary_sorted.to_excel(writer, index=False, sheet_name='Summary_PIC')
                
                st.download_button(
                    label="📥 Download Excel (Tabel Ini)",
                    data=output_summary.getvalue(),
                    file_name=f"Rekap_Perhitungan_PIC_{wib_now.strftime('%Y%m%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True
                )

            fmt = {c: '{:.0f}' for c in SOURCE_COLS + ['Total Tiket', 'Sisa Target']}
            fmt['Ratio'] = '{:.2f}'
            tbl = df_summary_sorted.style.format(fmt)
            tbl = style_cells(tbl, cat_cell_style, subset=['Kategori Produktivitas'])
            tbl = style_cells(tbl, remark_cell_style, subset=['Remark'])
            tbl = style_cells(tbl, ratio_cell_style, subset=['Ratio'])
            show_df(tbl, hide_index=True)

            # --- FITUR BARU: TOMBOL DOWNLOAD UNTUK SETIAP ROW (PER PIC) ---
            section_title("📥 Export Rincian per PIC (Row-by-Row)", "Unduh hasil perhitungan auto (Ratio, Sisa Target) beserta daftar tiket spesifik untuk masing-masing personel.")
            with st.expander("Buka Tabel Download Per Baris"):
                h1, h2, h3, h4, h5 = st.columns([3, 2.5, 1.5, 2, 3])
                h1.markdown("**Nama PIC**")
                h2.markdown("**Area (NOP)**")
                h3.markdown("**Total Tiket**")
                h4.markdown("**Status**")
                h5.markdown("**Aksi (Download)**")
                st.markdown("<hr style='margin: 8px 0;'>", unsafe_allow_html=True)
                
                for idx, row in df_master.sort_values(['Ratio', 'Total Tiket', 'Nama PIC']).iterrows():
                    c1, c2, c3, c4, c5 = st.columns([3, 2.5, 1.5, 2, 3])
                    c1.write(f"**{row['Nama PIC']}**")
                    c2.write(f"{row['NOP']}")
                    c3.write(f"{row['Total Tiket']}")
                    
                    cat_slug = CATEGORY_META[row['Kategori Produktivitas']]['slug']
                    c4.markdown(f'<span class="chip {cat_slug}">{row["Kategori Produktivitas"]}</span>', unsafe_allow_html=True)
                    
                    # Menggabungkan Perhitungan Auto dan Raw Data Tiket
                    pic_summary = row[table_cols].to_frame().T
                    pic_raw = df_raw[df_raw['Nama PIC'] == row['Nama PIC']]
                    
                    csv_text = "--- PERHITUNGAN AUTO KPI ---\n"
                    csv_text += pic_summary.to_csv(index=False)
                    csv_text += "\n--- DAFTAR TIKET (RAW DATA) ---\n"
                    csv_text += pic_raw.to_csv(index=False)
                    csv_data = csv_text.encode('utf-8')
                    
                    c5.download_button(
                        label="⬇️ Download Hasil & Data",
                        data=csv_data,
                        file_name=f"Perhitungan_dan_Tiket_{row['Nama PIC'].replace(' ', '_')}_{d_start.strftime('%Y%m%d')}.csv",
                        key=f"dl_calc_row_{idx}_{row['Nama PIC']}"
                    )
            
            section_title("Visualisasi Performa", "Komposisi sumber tiket dan posisi rasio setiap PIC terhadap target.")
            col_chart1, col_chart2 = st.columns(2)
            with col_chart1:
                with panel():
                    fig_bar = px.bar(df_master.sort_values('Total Tiket', ascending=False), x='Nama PIC', y=SOURCE_COLS,
                                     title="Komposisi Perolehan Tiket per PIC", color_discrete_map=SOURCE_COLORS)
                    show_chart(style_fig(fig_bar))
            with col_chart2:
                with panel():
                    fig_ratio = px.bar(df_master.sort_values('Ratio', ascending=False), x='Nama PIC', y='Ratio',
                                       color='Kategori Produktivitas',
                                       color_discrete_map={c: CATEGORY_META[c]['color'] for c in CATEGORY_ORDER},
                                       category_orders={'Kategori Produktivitas': CATEGORY_ORDER},
                                       title="Rasio Produktivitas")
                    fig_ratio.add_hline(y=1.0, line_dash="dash")
                    show_chart(style_fig(fig_ratio))

        if breakdown['NOP'].nunique() > 1:
            section_title("Perbandingan Antar Area (NOP)")
            cat_counts = pd.crosstab(breakdown['NOP'], breakdown['Kategori Produktivitas']).reindex(columns=CATEGORY_ORDER, fill_value=0)
            nop_tbl = cat_counts.copy()
            nop_tbl.insert(0, 'Total PIC', breakdown.groupby('NOP').size())
            nop_tbl['Compliance %'] = (nop_tbl['Good'] / nop_tbl['Total PIC'] * 100)
            nop_tbl['Total Tiket'] = breakdown.groupby('NOP')['Total Tiket'].sum()
            nop_tbl['Rata-rata Rasio'] = breakdown.groupby('NOP')['Ratio'].mean()
            nop_tbl = nop_tbl.sort_values(['Compliance %', 'Total PIC']).reset_index()
            c_n1, c_n2 = st.columns([1.15, 1])
            with c_n1:
                nop_style = nop_tbl.style.format({'Compliance %': '{:.0f}%', 'Rata-rata Rasio': '{:.2f}', 'Total Tiket': '{:.0f}'})
                for c in CATEGORY_ORDER:
                    nop_style = style_cells(nop_style, (lambda v, _c=c: cat_cell_style(_c) if v > 0 else ''), subset=[c])
                show_df(nop_style, hide_index=True)
            with c_n2:
                with panel():
                    nop_long = cat_counts.reset_index().melt(id_vars='NOP', var_name='Kategori', value_name='Jumlah PIC')
                    fig_nop = px.bar(nop_long, y='NOP', x='Jumlah PIC', color='Kategori', orientation='h',
                                     color_discrete_map={c: CATEGORY_META[c]['color'] for c in CATEGORY_ORDER},
                                     category_orders={'Kategori': CATEGORY_ORDER})
                    show_chart(style_fig(fig_nop, height=max(300, 60 * breakdown['NOP'].nunique() + 120), rotate=False))

    with tab2:
        section_title("Matriks Rasio Produktivitas Bulanan")
        df_matrix_raw = df_raw.dropna(subset=['Tanggal Utama']).copy()
        df_matrix_raw['Bulan_Sort'] = df_matrix_raw['Tanggal Utama'].dt.to_period('M')
        df_matrix_raw['DaysInMonth'] = df_matrix_raw['Tanggal Utama'].dt.daysinmonth
        monthly_tickets = df_matrix_raw.groupby(['Nama PIC', 'Bulan_Sort', 'DaysInMonth']).size().reset_index(name='Tickets')

        if monthly_tickets.empty:
            note("info", "Belum ada tiket bertanggal pada data.")
        else:
            monthly_tickets['Ratio'] = monthly_tickets['Tickets'] / monthly_tickets['DaysInMonth']
            matrix_pivot = monthly_tickets.pivot(index='Nama PIC', columns='Bulan_Sort', values='Ratio').fillna(0)
            available_months = sorted(matrix_pivot.columns)

            if not master_pic_df.empty:
                missing_matrix = [p for p in master_pic_df['Nama PIC'].unique() if p not in matrix_pivot.index]
                if missing_matrix:
                    matrix_pivot = pd.concat([matrix_pivot, pd.DataFrame(0.0, index=missing_matrix, columns=matrix_pivot.columns)])
            matrix_pivot.index.name = 'Nama PIC'

            col_m1, col_m2 = st.columns(2)
            selected_months = col_m1.multiselect("Pilih Bulan", options=available_months,
                                                 default=available_months[-4:] if len(available_months) >= 4 else available_months,
                                                 format_func=lambda x: x.strftime('%B %Y'))
            all_matrix_pics = sorted(matrix_pivot.index.tolist())
            selected_matrix_pics = col_m2.multiselect("Filter Nama PIC", options=all_matrix_pics, default=[])

            if selected_months:
                matrix_display = matrix_pivot[selected_months].copy()
                threshold_good = 3 if len(selected_months) == 4 else (len(selected_months) - 1 if len(selected_months) > 1 else 1)
                def calculate_remark(row):
                    good_months = sum(row >= 1.0)
                    return "Good" if good_months >= threshold_good else "Bad"
                matrix_display['Remark'] = matrix_display.apply(calculate_remark, axis=1)
                rename_cols = {col: col.strftime('%b-%y') for col in selected_months}
                matrix_display = matrix_display.rename(columns=rename_cols)
                month_str_cols = list(rename_cols.values())

                if selected_matrix_pics:
                    matrix_display = matrix_display[matrix_display.index.isin(selected_matrix_pics)]

                n_good_pic = int((matrix_display['Remark'] == 'Good').sum())
                n_bad_pic = int((matrix_display['Remark'] == 'Bad').sum())
                kpi_strip([
                    ("PIC pada matriks", f"{len(matrix_display):,}", f"{len(selected_months)} bulan dipilih"),
                    ("Remark Good", f"{n_good_pic:,}", f"Rasio ≥ 1.0 minimal {threshold_good} dari {len(selected_months)} bulan"),
                    ("Remark Bad", f"{n_bad_pic:,}", "Belum konsisten"),
                ])
                matrix_style = style_cells(matrix_display.style.format({col: "{:.2f}" for col in month_str_cols}), matrix_cell_style)
                show_df(matrix_style)

    with tab3:
        excluded_from_wa = ['darli', 'indra', 'riko setiadi', 'riki hidayat']
        broadcast_df = breakdown[~breakdown['Nama PIC'].str.lower().apply(lambda x: any(ex in x for ex in excluded_from_wa))]
        render_wa_tab(
            broadcast_all=broadcast_df, has_data=has_data, n_sources=n_sources,
            nops_display=describe_nops(selected_nops, available_nops, 8),
            d_start=d_start, d_end=d_end, target_days=target_days,
            waktu_str=wib_now.strftime("%d %b %Y - %H:%M WIB"),
            excluded_count=len(breakdown) - len(broadcast_df),
        )

    with tab4:
        section_title("Master Database Gabungan")
        col_f1, col_f2 = st.columns(2)
        filter_source = col_f1.multiselect("Filter Sumber Kategori", options=df_raw['Source'].unique(), default=df_raw['Source'].unique())
        filter_nama = col_f2.text_input("Cari Nama PIC di Database")

        df_export = df_raw.copy()
        if filter_source:
            df_export = df_export[df_export['Source'].isin(filter_source)]
        if filter_nama:
            df_export = df_export[df_export['Nama PIC'].str.contains(filter_nama, case=False, na=False)]
        df_export['Tanggal Utama'] = pd.to_datetime(df_export['Tanggal Utama'], errors='coerce').dt.strftime('%Y-%m-%d %H:%M:%S')

        kpi_strip([
            ("Baris data", f"{len(df_export):,}", "Sesuai filter aktif"),
            ("PIC unik", f"{df_export['Nama PIC'].nunique():,}", "Pada data tampil"),
            ("Sumber aktif", f"{df_export['Source'].nunique()}", "Dari PMS, PMG, FNA, BPS, TS"),
        ])
        show_df(df_export)

        sheets = [("Master Raw Data", df_export, False)]
        summary_cols = ['Nama PIC', 'NOP'] + SOURCE_COLS + ['Total Tiket', 'Ratio', 'Kategori Produktivitas', 'Remark', 'Sisa Target']
        sheets.append(("Summary Per PIC", df_master[summary_cols], False))
        if not matrix_display.empty:
            md = matrix_display.reset_index()
            md.columns = ['Nama PIC'] + list(md.columns[1:])
            sheets.append(("Matriks Bulanan", md, True))
        st.download_button(
            label="Download Master Database ke Excel (.xlsx)",
            data=build_excel(sheets),
            file_name=f"Master_KPI_Filtered_NOP_{wib_now.strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    # === TAB 5: VALIDASI NAMA PIC ===
    with tab5:
        section_title("Tracking & Validasi Nama PIC", "Sesuaikan jika terdapat nama ditarikan tiket yang sedikit berbeda dengan Master Data.")
        if 'mapping_df' in st.session_state and not st.session_state['mapping_df'].empty:
            note("warn", "Ditemukan nama pada tiket yang tidak sama persis dengan Master Data. Sistem telah mencoba mencocokkan otomatis (Auto-Mapped). "
                         "Anda dapat mengedit kolom <b>Nama di Master Data</b> secara manual di tabel bawah jika hasil otomatis kurang tepat.")
            
            master_choices = [""] + sorted(master_pic_df['Nama PIC'].unique().tolist())
            
            edited_df = st.data_editor(
                st.session_state['mapping_df'],
                column_config={
                    "Nama Tarikan (Asli)": st.column_config.TextColumn("Nama Tarikan (Asli)", disabled=True),
                    "Nama di Master Data": st.column_config.SelectboxColumn(
                        "Nama di Master Data",
                        help="Pilih nama yang benar sesuai list master",
                        options=master_choices,
                        required=False
                    ),
                    "Status": st.column_config.TextColumn("Status", disabled=True)
                },
                use_container_width=True,
                key="editor_mapping",
                num_rows="fixed"
            )
            
            if st.button("Simpan Perubahan & Update Data", type="primary"):
                has_changes = False
                for idx, row in edited_df.iterrows():
                    orig = row['Nama Tarikan (Asli)']
                    new_val = row['Nama di Master Data']
                    if pd.notna(new_val) and str(new_val).strip() != "":
                        if orig not in st.session_state['name_overrides'] or st.session_state['name_overrides'].get(orig) != new_val:
                            st.session_state['name_overrides'][orig] = new_val
                            has_changes = True
                    else:
                        if orig in st.session_state['name_overrides']:
                            del st.session_state['name_overrides'][orig]
                            has_changes = True
                            
                if has_changes:
                    st.success("Perubahan mapping nama berhasil disimpan! Sedang memperbarui dashboard...")
                    st.rerun()
                else:
                    st.info("Tidak ada perubahan baru untuk disimpan.")
        else:
            note("ok", "Luar biasa! Seluruh nama PIC dari data tarikan tiket sudah cocok 100% dengan nama di file Master.")

    # === TAB 6: INSPEKSI TOWER (COMBAT) ===
    with tab6:
        section_title("Tracker Inspeksi & Penguatan Tower (Combat)", "Monitoring khusus kunjungan lapangan untuk pengecekan kemiringan dan fisik tower.")
        if file_combat is not None:
            try:
                # Membaca data site combat
                if file_combat.name.lower().endswith('.csv'):
                    df_combat_raw = tiara.read_table(file_combat.getvalue())
                else:
                    xls_c = pd.ExcelFile(file_combat)
                    sheet_to_use = 'Combat NOP Palangkaraya' if 'Combat NOP Palangkaraya' in xls_c.sheet_names else xls_c.sheet_names[0]
                    df_combat_raw = pd.read_excel(file_combat, sheet_name=sheet_to_use)
                
                if 'siteid' in df_combat_raw.columns:
                    # Inisialisasi status kunjungan di session state jika belum ada
                    if 'combat_tracker' not in st.session_state:
                        # Membuat kolom tracking tambahan
                        df_c = df_combat_raw.copy()
                        df_c['Status Kunjungan'] = 'Belum Dikunjungi'
                        df_c['Update Foto Fisik'] = False
                        df_c['Cek Kemiringan (Tilt)'] = False
                        df_c['PIC Inspeksi'] = ''
                        df_c['Tanggal Inspeksi'] = pd.NaT
                        df_c['Keterangan/Saran Perkuatan'] = ''
                        st.session_state['combat_tracker'] = df_c
                    
                    df_combat_display = st.session_state['combat_tracker']
                    
                    # Statistik Cepat
                    total_combat = len(df_combat_display)
                    visited = len(df_combat_display[df_combat_display['Status Kunjungan'] == 'Sudah Dikunjungi'])
                    
                    kpi_strip([
                        ("Total Site Combat", f"{total_combat}", "Perlu diinspeksi"),
                        ("Sudah Dikunjungi", f"{visited}", "Telah di-update"),
                        ("Sisa Target", f"{total_combat - visited}", "Belum diinspeksi"),
                        ("Progress", f"{(visited/total_combat*100) if total_combat else 0:.1f}%", "Penyelesaian inspeksi")
                    ])
                    
                    note("info", "Tabel di bawah bersifat interaktif. Anda bisa langsung menceklis status foto/kemiringan, memilih PIC, dan mengisi keterangan perkuatan tower.")
                    
                    # Data Editor
                    edited_combat = st.data_editor(
                        df_combat_display,
                        column_config={
                            "No": st.column_config.NumberColumn(disabled=True),
                            "siteid": st.column_config.TextColumn("Site ID", disabled=True),
                            "sitename": st.column_config.TextColumn("Nama Site", disabled=True),
                            "Tower Type": st.column_config.TextColumn(disabled=True),
                            "Prio": st.column_config.TextColumn(disabled=True),
                            "Status Kunjungan": st.column_config.SelectboxColumn(
                                "Status Kunjungan", options=["Belum Dikunjungi", "Dijadwalkan", "Sudah Dikunjungi"]
                            ),
                            "Update Foto Fisik": st.column_config.CheckboxColumn("Foto Fisik OK?"),
                            "Cek Kemiringan (Tilt)": st.column_config.CheckboxColumn("Cek Kemiringan OK?"),
                            "PIC Inspeksi": st.column_config.SelectboxColumn(
                                "PIC Inspeksi", options=[""] + sorted(master_pic_df['Nama PIC'].tolist()) if not master_pic_df.empty else [""]
                            ),
                            "Tanggal Inspeksi": st.column_config.DateColumn("Tanggal Inspeksi"),
                            "Keterangan/Saran Perkuatan": st.column_config.TextColumn("Catatan Perkuatan/Kondisi")
                        },
                        hide_index=True,
                        use_container_width=True,
                        key="combat_editor"
                    )
                    
                    if st.button("Simpan Progress Inspeksi", type="primary"):
                        st.session_state['combat_tracker'] = edited_combat
                        st.success("Data inspeksi site combat berhasil disimpan di sesi ini!")
                        st.rerun()
                        
                    # Download hasil inspeksi
                    csv_combat = st.session_state['combat_tracker'].to_csv(index=False).encode('utf-8')
                    st.download_button(
                        label="📥 Download Data Tracker Inspeksi (CSV)",
                        data=csv_combat,
                        file_name=f"Tracker_Inspeksi_Combat_{wib_now.strftime('%Y%m%d')}.csv",
                        mime="text/csv",
                        use_container_width=False
                    )
                else:
                    note("warn", "Format file excel Combat tidak sesuai (tidak menemukan kolom 'siteid'). Pastikan file yang diupload benar.")
            except Exception as e:
                st.error(f"Gagal membaca file combat: {e}")
        else:
            note("info", "Silakan unggah file excel 'Data Site Combat/Tower' di panel sidebar (opsi ke-4) untuk mengaktifkan fitur tracker inspeksi ini.")

else:
    for t in (tab1, tab2, tab3, tab4, tab5, tab6):
        with t:
            note("info", "<b>Belum ada data untuk ditampilkan.</b> Unggah file sumber pada panel kiri.")
