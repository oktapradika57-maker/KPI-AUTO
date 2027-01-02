"""Pembacaan & analisa export tiket TIARA (BPS, TS, FNA).

Modul ini murni pandas (tanpa Streamlit) supaya mudah diuji.
Acuan validasi adalah kolom "iWFM Ticket Number": awalan BPS- / TS- / FNA- menentukan
jenis tiket. Nama file dan nomor TIARA TIDAK dipakai, karena tiket FNA bernomor TIARA "TSF...".
"""
import os
import csv
import io
import re
from datetime import datetime

import pandas as pd

VERSI_BERKAS = os.path.getmtime(__file__)     # dipakai app.py untuk mengenali modul lama setelah pembaruan

TIARA_SOURCES = ['BPS', 'TS', 'FNA']
COL_IWFM = 'iWFM Ticket Number'
REQUIRED = [COL_IWFM, 'Site ID', 'Site Name', 'Ticket Status', 'Created Time',
            'PIC Take Over Ticket', 'Take Over Time', 'Check In Time']
TIME_COLS = {
    'Created Time': 'Dibuat', 'Take Over Time': 'Take Over', 'Check In Time': 'Check In',
    'Submitted Time': 'Submit', 'Cleared Time': 'Site Up', 'SLA End Time': 'Batas SLA',
}
TEXT_COLS = {
    COL_IWFM: 'Ticket ID', 'TIARA Ticket Number': 'No TIARA', 'Site ID': 'Site ID', 'Site Name': 'Site Name',
    'Site Class': 'Kelas Site', 'Ticket Status': 'Status', 'NOP': 'NOP', 'Assigned Group': 'Grup',
    'PIC Take Over Ticket': 'PIC', 'SLA Status': 'SLA Status',
}
EMPTY = {'', '-', 'nan', 'none', 'nat', 'null'}
FINAL_STATUS = {'closed', 'cancelled', 'site already up', 'resolved', 'submitted'}

ACT_TAKE, ACT_CHECKIN, ACT_SUBMIT, ACT_CLOSE = (
    'Belum diambil', 'Belum check-in', 'Belum submit', 'Site sudah up, tiket masih terbuka')
ACTIONS = [ACT_TAKE, ACT_CHECKIN, ACT_SUBMIT, ACT_CLOSE]
SLA_LATE, SLA_SOON, SLA_OK, SLA_NONE = 'Lewat SLA', 'Sisa < 2 jam', 'Dalam SLA', 'Tanpa SLA'
SLA_ORDER = [SLA_LATE, SLA_SOON, SLA_OK, SLA_NONE]


class TiaraFormatError(ValueError):
    """File bukan export TIARA yang dikenali."""


def _text(s):
    s = s.astype('string').str.strip()
    return s.mask(s.str.lower().isin(EMPTY))


def parse_times(s):
    """Kembalikan (waktu, tidak_valid). Tanggal sebelum tahun 2000 (mis. 1970-01-01) dianggap tidak valid."""
    raw = _text(s)
    iso = raw.str.match(r'^\d{4}-').fillna(False).astype(bool)
    out = pd.Series(pd.NaT, index=s.index, dtype='datetime64[ns]')
    if iso.any():
        out[iso] = pd.to_datetime(raw[iso], errors='coerce', format='mixed').astype('datetime64[ns]')
    other = raw.notna() & ~iso      # CSV yang disimpan ulang lewat Excel Indonesia: 30/12/2026 8:05
    if other.any():
        out[other] = pd.to_datetime(raw[other], errors='coerce', format='mixed', dayfirst=True).astype('datetime64[ns]')
    out = out.mask(out < pd.Timestamp('2000-01-01'))
    return out, raw.notna() & out.isna()


def is_system(name):
    """'SWFM - System' / 'iWFM - System' adalah akun sistem, bukan orang lapangan."""
    return name.str.contains(r'\bsystem\b', case=False, regex=True).fillna(False).astype(bool)


def read_table(file_bytes, **kw):
    """Baca Excel atau CSV. Format dikenali dari isi file, bukan dari ekstensinya.

    Baris CSV yang kolomnya berlebih dilewati; jumlahnya ada di df.attrs['baris_rusak'].
    """
    if file_bytes[:4] in (b'PK\x03\x04', b'\xd0\xcf\x11\xe0'):
        return pd.read_excel(io.BytesIO(file_bytes), **kw)
    if file_bytes[:2] in (b'\xff\xfe', b'\xfe\xff'):
        text = file_bytes.decode('utf-16')
    else:
        try:
            text = file_bytes.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = file_bytes.decode('cp1252', errors='replace')
    if text[:4].lower() == 'sep=':      # baris petunjuk pemisah dari Excel
        text = text.split('\n', 1)[-1]
    first = text.lstrip().split('\n', 1)[0]
    sep = max(',;\t|', key=first.count)
    rows = [r for r in csv.reader(io.StringIO(text, newline=''), delimiter=sep) if any(c.strip() for c in r)]
    if not rows:
        return pd.DataFrame()
    n = len(rows[0])
    good = [r[:n] + [''] * (n - len(r)) for r in rows if not any(c.strip() for c in r[n:])]
    clean = io.StringIO()
    csv.writer(clean).writerows(good)
    clean.seek(0)
    df = pd.read_csv(clean, low_memory=False, **kw)
    df.attrs['baris_rusak'] = len(rows) - len(good)
    return df


def _snapshot(file_name, created):
    """Waktu export dari nama file (…-20261230083429-…); cadangan: tiket terbaru di dalam file."""
    m = re.search(r'(20\d{12})', file_name)
    if m:
        try:
            return pd.Timestamp(datetime.strptime(m.group(1), '%Y%m%d%H%M%S'))
        except ValueError:
            pass
    return created.max()


def read_tiara(file_bytes, file_name):
    """Baca satu export TIARA menjadi tabel baku, satu baris per baris export."""
    raw = read_table(file_bytes, dtype=str)
    lookup = {re.sub(r'\s+', ' ', str(c)).strip().lower(): c for c in raw.columns}
    missing = [c for c in REQUIRED if c.lower() not in lookup]
    if missing:
        raise TiaraFormatError('kolom tidak ditemukan: ' + ', '.join(missing))

    def col(name):
        c = lookup.get(name.lower())
        return raw[c] if c is not None else pd.Series(pd.NA, index=raw.index, dtype='string')

    df = pd.DataFrame({new: _text(col(old)) for old, new in TEXT_COLS.items()})
    for old, new in TIME_COLS.items():
        df[new], bad = parse_times(col(old))
        if new == 'Check In':
            df['Check In Rusak'] = bad
    df['Ticket ID'] = df['Ticket ID'].str.upper()
    df['Source'] = df['Ticket ID'].str.extract(r'^(BPS|TS|FNA)-\d', expand=False)
    df['Akun Sistem'] = is_system(df['PIC'])
    df['PIC'] = df['PIC'].mask(df['Akun Sistem'])
    df['Snapshot'] = _snapshot(file_name, df['Dibuat'])
    df.attrs['baris_rusak'] = raw.attrs.get('baris_rusak', 0)
    return df


def combine(frames):
    """Gabungkan beberapa export. Satu nomor iWFM dihitung satu kali.

    Mengembalikan (tiket_valid, info). Export terbaru menang untuk nomor TIARA yang sama; bila beberapa
    nomor TIARA berbagi satu nomor iWFM, dipakai baris dengan progres paling jauh.
    """
    df = pd.concat(frames, ignore_index=True)
    n_rows = len(df)
    df = df.sort_values('Snapshot', ascending=False, kind='stable')
    df = df[df['No TIARA'].isna() | ~df.duplicated('No TIARA')]
    n_resent = n_rows - len(df)
    invalid = df[df['Source'].isna()]
    df = df[df['Source'].notna()]
    rank = (df['Check In'].notna() * 8 + df['Take Over'].notna() * 4
            + df['PIC'].notna() * 2 + df['Status'].str.lower().isin(FINAL_STATUS) * 1)
    df = df.assign(_r=rank).sort_values('_r', ascending=False, kind='stable')
    n_before = len(df)
    df = df.drop_duplicates('Ticket ID').drop(columns='_r').sort_values('Dibuat', ascending=False)
    info = dict(baris=n_rows, terulang=n_resent, duplikat=n_before - len(df), tidak_valid=len(invalid))
    return df.reset_index(drop=True), info


def kpi_rows(t):
    """Tiket yang menambah KPI: check-in valid dan ada nama PIC take over (konsep sama dengan SWFM)."""
    v = t[t['Check In'].notna() & t['PIC'].notna()]
    return pd.DataFrame({
        'Source': v['Source'], 'Ticket ID': v['Ticket ID'], 'Site ID': v['Site ID'], 'Site Name': v['Site Name'],
        'Nama PIC': v['PIC'], 'Status': 'Visit', 'Take Over Date': v['Take Over'],
        'Check In At': v['Check In'], 'Tanggal Utama': v['Check In'], 'NOP Tiket': v['NOP'],
    })


def add_control(t, now, fast_minutes=2):
    """Tambahkan tahap, tindakan, prioritas SLA, durasi, dan temuan kejanggalan per tiket."""
    t = t.copy()
    is_open = ~t['Status'].str.lower().isin(FINAL_STATUS)
    taken = t['Take Over'].notna()
    checked = t['Check In'].notna()
    cleared = t['Site Up'].notna()
    # "Diambil" = ada orang lapangan yang menekan take over, bukan akun sistem
    t['Diambil'] = taken & t['PIC'].notna()

    action = pd.Series(pd.NA, index=t.index, dtype='string')
    action[is_open & ~taken] = ACT_TAKE
    action[is_open & taken & ~checked] = ACT_CHECKIN
    action[is_open & checked] = ACT_SUBMIT
    action[is_open & cleared] = ACT_CLOSE
    t['Tindakan'] = action

    t['Sisa SLA (jam)'] = ((t['Batas SLA'] - now).dt.total_seconds() / 3600).round(1)
    t['Umur (jam)'] = ((now - t['Dibuat']).dt.total_seconds() / 3600).round(1)
    sla = pd.Series(SLA_OK, index=t.index, dtype='string')
    sla[t['Sisa SLA (jam)'] < 2] = SLA_SOON
    sla[t['Sisa SLA (jam)'] < 0] = SLA_LATE
    sla[t['Batas SLA'].isna()] = SLA_NONE
    t['Prioritas'] = sla.where(is_open)

    t['Respon (menit)'] = ((t['Take Over'] - t['Dibuat']).dt.total_seconds() / 60).round(1)
    t['TO ke Check In (jam)'] = ((t['Check In'] - t['Take Over']).dt.total_seconds() / 3600).round(2)
    t['Check In ke Submit (menit)'] = ((t['Submit'] - t['Check In']).dt.total_seconds() / 60).round(1)

    rules = [
        ('Selesai tanpa check-in', t['Diambil'] & ~checked & ~t['Check In Rusak'] & ~is_open
         & (t['Status'].str.lower() != 'cancelled')),
        ('Jam check-in rusak', t['Check In Rusak']),
        ('Check-in sebelum take over', t['TO ke Check In (jam)'] < 0),
        (f'Submit < {fast_minutes:g} menit setelah check-in',
         t['PIC'].notna() & (t['Check In ke Submit (menit)'] < fast_minutes)),
        ('Take over setelah site up', t['Diambil'] & (t['Take Over'] > t['Site Up'])),
        ('Check-in tanpa nama PIC', checked & t['PIC'].isna()),
    ]
    notes = pd.Series('', index=t.index, dtype='object')
    for label, mask in rules:
        mask = mask.fillna(False).astype(bool)
        notes[mask] = notes[mask].map(lambda x, _l=label: f'{x}; {_l}' if x else _l)
    t['Temuan'] = notes
    t.attrs['aturan'] = [label for label, _ in rules]
    return t


def action_queue(t):
    """Tiket terbuka, paling mendesak di atas; di dalam 'Lewat SLA' yang baru lewat didahulukan."""
    q = t[t['Tindakan'].notna()].copy()
    q['_p'] = q['Prioritas'].map({k: i for i, k in enumerate(SLA_ORDER)}).astype(float)
    q['_a'] = (q['Tindakan'] == ACT_CLOSE).astype(int)
    q['_s'] = q['Sisa SLA (jam)'].abs()
    return q.sort_values(['_a', '_p', '_s'], kind='stable').drop(columns=['_p', '_a', '_s'])


def pic_discipline(t, roster=()):
    """Rekap per PIC. `roster` = nama master yang tetap ditampilkan walau belum pernah take over."""
    g = t[t['Diambil'] & (t['Status'].str.lower() != 'cancelled')]   # tiket batal bukan kesalahan PIC
    out = g.groupby('PIC').agg(**{
        'Take Over': ('Ticket ID', 'size'),
        'Check In': ('Check In', 'count'),
        'Masih Terbuka': ('Tindakan', 'count'),
        'Respon Median (menit)': ('Respon (menit)', 'median'),
        'TO ke Check In Median (jam)': ('TO ke Check In (jam)', 'median'),
        'Temuan': ('Temuan', lambda s: int((s != '').sum())),
    })
    names = list(out.index) + sorted(set(roster) - set(out.index))
    out = out.reindex(names)
    counts = ['Take Over', 'Check In', 'Masih Terbuka', 'Temuan']
    out[counts] = out[counts].fillna(0).astype(int)
    out['% Check In'] = (out['Check In'] / out['Take Over'].where(out['Take Over'] > 0) * 100).round(0)

    def grade(r):
        if r['Take Over'] == 0: return 'Belum ambil tiket'
        if r['% Check In'] >= 80: return 'Disiplin'
        return 'Perlu dibina' if r['% Check In'] >= 50 else 'Kritis'
    out['Penilaian'] = out.apply(grade, axis=1) if len(out) else pd.Series(dtype='object')
    out.index.name = 'Nama PIC'
    return out.reset_index()


def group_summary(t):
    """Rekap per grup/cluster: satu-satunya penanggung jawab untuk tiket yang belum diambil siapa pun."""
    a = t[t['Status'].str.lower() != 'cancelled'].copy()
    a['Grup'] = a['Grup'].fillna('Tanpa grup')
    a['_take'] = a['Tindakan'].eq(ACT_TAKE).fillna(False).astype(bool)
    a['_late'] = (a['Prioritas'].eq(SLA_LATE) & a['Tindakan'].ne(ACT_CLOSE)).fillna(False).astype(bool)
    out = a.groupby('Grup').agg(**{
        'Total Tiket': ('Ticket ID', 'size'), 'Diambil Lapangan': ('Diambil', 'sum'),
        'Check In': ('Check In', 'count'), 'Belum Diambil': ('_take', 'sum'),
        'Terbuka Lewat SLA': ('_late', 'sum'),
    })
    out['% Diambil'] = (out['Diambil Lapangan'] / out['Total Tiket'] * 100).round(1)
    return out.sort_values(['Belum Diambil', 'Terbuka Lewat SLA'], ascending=False).reset_index()
