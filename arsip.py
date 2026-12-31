"""Simpan tiket Tiara, PM Site, dan PM Genset ke Supabase supaya bisa dibandingkan dengan request dana di SiRapi.

Modul ini tanpa Streamlit supaya mudah diuji. Aturan `kunci` harus sama dengan analisa_tiket.py di SiRapi.
"""
import re

import pandas as pd
import requests

import maintenance
import tiara

BATCH = 500
TIME_FIELDS = {'dibuat': 'Dibuat', 'take_over': 'Take Over', 'check_in': 'Check In', 'submit': 'Submit'}
TEXT_FIELDS = {'no_tiara': 'No TIARA', 'site_id': 'Site ID', 'site_name': 'Site Name', 'nop': 'NOP', 'pic': 'PIC', 'status': 'Status'}


class ArsipError(RuntimeError):
    """Penyimpanan gagal; pesannya aman ditampilkan ke pengguna."""


def kunci(nomor):
    """'FNA-20261230-00000105' -> 'FNA2026123000000105', supaya salah tulis tanda hubung tidak berpengaruh."""
    return '' if pd.isna(nomor) else re.sub(r'[^A-Z0-9]', '', str(nomor).upper())


def _waktu(x):
    return None if pd.isna(x) else pd.Timestamp(x).isoformat(timespec='seconds')


def _baris(r, nomor, sumber):
    out = {'kunci_utama': kunci(nomor), 'nomor': str(nomor), 'sumber': sumber, 'posisi_data': _waktu(r['Snapshot'])}
    out.update({f: None if pd.isna(r.get(c)) else str(r.get(c)) for f, c in TEXT_FIELDS.items()})
    out.update({f: _waktu(r.get(c)) for f, c in TIME_FIELDS.items()})
    return out


def dari_tiara(frames):
    """(tiket, unggah) dari hasil tiara.read_tiara. Semua status ikut, termasuk yang belum diambil atau dibatalkan."""
    if not frames: return [], []
    frames = [f[f['Snapshot'].notna()] for f in frames]
    tiket, _ = tiara.combine(frames)
    semua = pd.concat(frames, ignore_index=True)
    nomor_lain = {}
    for iwfm, no in zip(semua['Ticket ID'], semua['No TIARA']):
        if kunci(iwfm) and kunci(no): nomor_lain.setdefault(kunci(iwfm), set()).add(kunci(no))

    rows = {}
    for r in tiket.to_dict('records'):
        b = _baris(r, r['Ticket ID'], r['Source'])
        rows[b['kunci_utama']] = dict(b, kunci=sorted({b['kunci_utama']} | nomor_lain.get(b['kunci_utama'], set())))
    # Belum punya nomor iWFM yang dikenali: tetap disimpan dengan nomor TIARA karena tim kadang menulis nomor itu
    sisa = semua[semua['Source'].isna() & semua['No TIARA'].notna()].sort_values('Snapshot', ascending=False)
    for r in sisa.to_dict('records'):
        b = _baris(r, r['No TIARA'], 'TIARA')
        rows.setdefault(b['kunci_utama'], dict(b, kunci=sorted({b['kunci_utama'], kunci(r['Ticket ID'])} - {''})))

    # NOP di Tiara tidak selalu sama dengan NOP di SiRapi (mis. Ketapang), jadi cakupan dicatat per site
    site_nop = semua.dropna(subset=['Site ID', 'NOP']).groupby('NOP')['Site ID'].agg(set).to_dict()
    unggah = []
    for f in frames:
        for sumber, g in f[f['Dibuat'].notna()].groupby('Source'):
            nops = sorted(g['NOP'].dropna().astype(str).unique())
            unggah.append({'sumber': sumber, 'nop': nops, 'site': sorted(set().union(*(site_nop.get(n, set()) for n in nops))),
                           'tgl_awal': g['Dibuat'].min().date().isoformat(), 'tgl_akhir': g['Dibuat'].max().date().isoformat(),
                           'posisi_data': _waktu(g['Snapshot'].max()), 'jumlah': len(g)})
    return list(rows.values()), unggah


def _tabel_pm(raw):
    """Samakan kolom export MAINTENANCE dan format PM lama. nomor_lain = nomor kedua tiket yang sama."""
    raw = raw.rename(columns=lambda c: re.sub(r'\s+', ' ', str(c)).strip())
    baru = maintenance.is_maintenance(raw)
    nama = ({'nomor': maintenance.COL_REF, 'nomor_lain': maintenance.COL_TICKET, 'Site ID': 'Site ID', 'Site Name': 'Site Name', 'Status': 'Status : Code'}
            if baru else {'nomor': 'Ticket No', 'Site ID': 'Site', 'Site Name': 'Site Name', 'NOP': 'NOP', 'PIC': 'PIC', 'Status': 'Status', 'Submit': 'Submitted Date'})
    hilang = [nama[k] for k in ('nomor', 'Site ID', 'Status') if nama[k] not in raw.columns]
    if hilang: raise ArsipError('kolom tidak ditemukan: ' + ', '.join(hilang))
    df = pd.DataFrame({k: tiara._text(raw[c]) if c in raw.columns else pd.Series(pd.NA, index=raw.index, dtype='string') for k, c in nama.items()})
    if not baru:
        return df.assign(nomor_lain=pd.NA, Submit=tiara.parse_times(df['Submit'])[0])
    try:    # nama PIC, NOP, dan perbaikan baris bergeser mengikuti aturan KPI; statusnya disamakan supaya semua tiket ikut terbaca
        k = maintenance.kpi_rows(raw.assign(**{'Status : Code': 'CLOSED'}))
    except tiara.TiaraFormatError as e:
        raise ArsipError(str(e)) from None
    submit = tiara.parse_times(raw['Field Submit Time'])[0]
    return df.assign(nomor=df['nomor'].fillna(df['nomor_lain']), PIC=k['Nama PIC'].reindex(df.index), NOP=k['NOP Tiket'].reindex(df.index), Submit=submit)


def dari_pm(file_bytes, file_name, now):
    """(tiket, unggah) dari export PM Site (PMS) atau PM Genset (PMG), termasuk yang belum submit. Jenisnya mengikuti awalan nomor."""
    try:
        raw = tiara.read_table(file_bytes, dtype=str)
    except Exception:
        raise ArsipError(f'file {file_name} tidak terbaca') from None
    m = re.search(r'(20\d{12})', file_name)
    posisi = pd.to_datetime(m.group(1), format='%Y%m%d%H%M%S', errors='coerce') if m else pd.NaT
    if pd.isna(posisi): posisi = pd.Timestamp(now)
    df = _tabel_pm(raw).assign(Snapshot=posisi)
    df['nomor'] = df['nomor'].str.upper()
    df['sumber'] = df['nomor'].str.extract(r'^(PMS|PMG)\D*\d', expand=False)
    rows = {}
    for r in df[df['sumber'].notna()].to_dict('records'):
        b = _baris(r, r['nomor'], r['sumber'])
        rows[b['kunci_utama']] = dict(b, kunci=sorted({b['kunci_utama'], kunci(r['nomor_lain'])} - {''}))
    if not rows: raise ArsipError(f'tidak ada nomor tiket PMS atau PMG pada {file_name}')
    jumlah = pd.Series([r['sumber'] for r in rows.values()]).value_counts()
    return list(rows.values()), [{'sumber': s, 'nop': [], 'site': [], 'tgl_awal': None, 'tgl_akhir': None,
                                  'posisi_data': _waktu(posisi), 'jumlah': int(n)} for s, n in jumlah.items()]


class Store:
    """Tabel Supabase `tiket_tiara` dan `unggah_tiara` lewat REST."""

    def __init__(self, url, key, timeout=30):
        self.base = f"{url.strip().rstrip('/')}/rest/v1"
        self.headers = {'apikey': key.strip()}
        if key.strip().startswith('eyJ'):       # kunci service_role model lama (JWT)
            self.headers['Authorization'] = f'Bearer {key.strip()}'
        self.timeout = timeout

    def _call(self, method, table, headers=None, **kw):
        try:
            r = requests.request(method, f'{self.base}/{table}', headers={**self.headers, **(headers or {})}, timeout=self.timeout, **kw)
        except requests.RequestException:
            raise ArsipError('database tidak dapat dihubungi') from None
        if r.status_code in (401, 403): raise ArsipError('kunci database ditolak')
        if r.status_code == 404: raise ArsipError(f'tabel {table} belum dibuat')
        if not r.ok: raise ArsipError(f'database menjawab kode {r.status_code}')
        return r

    def simpan(self, tiket, unggah):
        """Rentang unggahan dicatat paling akhir: bila tiket gagal di tengah jalan, tidak ada yang keliru dianggap lengkap."""
        for i in range(0, len(tiket), BATCH):
            self._call('POST', 'tiket_tiara', params={'on_conflict': 'kunci_utama'}, json=tiket[i:i + BATCH],
                       headers={'Prefer': 'resolution=merge-duplicates,return=minimal'})
        if unggah:
            self._call('POST', 'unggah_tiara', json=unggah, headers={'Prefer': 'return=minimal'})

    def terakhir(self):
        """{sumber: waktu export terakhir yang tersimpan}."""
        r = self._call('GET', 'unggah_tiara', params={'select': 'sumber,posisi_data', 'order': 'posisi_data.desc', 'limit': 200})
        out = {}
        try:
            for x in r.json(): out.setdefault(x['sumber'], pd.Timestamp(x['posisi_data']))
        except (ValueError, KeyError, TypeError):
            raise ArsipError('jawaban database tidak dikenali') from None
        return out
