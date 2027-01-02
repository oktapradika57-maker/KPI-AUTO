"""Pembacaan export MAINTENANCE: PM Site (PMS) dan PM Genset (PMG). Murni pandas, tanpa Streamlit.

Jenis tiket ditentukan dari awalan nomor tiket, karena nama file kedua export sama-sama "MAINTENANCE_...".
"""
import os
import re

import pandas as pd

import tiara

VERSI_BERKAS = os.path.getmtime(__file__)     # dipakai app.py untuk mengenali modul lama setelah pembaruan

SOURCES = {'PMS': 'PM Site', 'PMG': 'PM Genset'}
COL_TICKET, COL_REF = 'Ticket : Ticket Number', 'Ticket : Ref Number 2'
REQUIRED = [COL_TICKET, 'Status : Code', 'Site ID', 'Site Name', 'Assignee : Name', 'Field Submit Time']
DONE_STATUS = {'submitted', 'closed', 'waiting approval amesty'}
# Export PMS tidak punya kolom NOP. Pasangan TO -> NOP ini terbaca di export Tiara dan PMG.
TO_NOP = {'TO KETAPANG': 'NOP PANGKALAN BUN', 'TO KOTAWARINGIN RAYA': 'NOP PANGKALAN BUN'}


def is_maintenance(df):
    return COL_TICKET in {_clean(c) for c in df.columns}


def _clean(c):
    return re.sub(r'\s+', ' ', str(c)).strip()


def kpi_rows(raw):
    """Tiket PMS/PMG yang menambah KPI: status SUBMITTED/CLOSED dan ada nama PIC.

    attrs['tanpa_submit'] = jumlah tiket yang tanggalnya memakai Schedule Date karena waktu submit tidak ada.
    """
    raw = raw.rename(columns=_clean)
    missing = [c for c in REQUIRED if c not in raw.columns]
    if missing:
        raise tiara.TiaraFormatError('kolom tidak ditemukan: ' + ', '.join(missing))

    def col(name):
        return tiara._text(raw[name]) if name in raw.columns else pd.Series(pd.NA, index=raw.index, dtype='string')

    ticket = col(COL_TICKET).str.upper()
    ref = col(COL_REF).str.upper()
    source = ticket.str.extract(r'^(PMS|PMG)', expand=False).fillna(ref.str.extract(r'^(PMS|PMG)', expand=False))
    submit, not_time = tiara.parse_times(raw['Field Submit Time'])
    # Sebagian baris export bergeser: username ada di "Assignee : Name" dan nama orang di "Field Submit Time"
    name = col('Assignee : Name')
    username = name.str.match(r'^\S+\.\S+\.\S+$').fillna(False).astype(bool)
    shifted = username & not_time & ~col('Field Submit Time').str.contains(r'\d', regex=True).fillna(False).astype(bool)
    name = name.mask(shifted, col('Field Submit Time'))
    schedule, _ = tiara.parse_times(col('Schedule Date'))
    nop = col('NOP : Name').fillna(col('TO : Name').str.upper().map(TO_NOP).astype('string'))

    ok = source.notna() & name.notna() & col('Status : Code').str.lower().isin(DONE_STATUS)
    out = pd.DataFrame({
        'Source': source, 'Ticket ID': ref.fillna(ticket), 'Site ID': col('Site ID'), 'Site Name': col('Site Name'),
        'Nama PIC': name, 'Status': col('Status : Code'), 'Take Over Date': pd.NaT, 'Check In At': pd.NaT,
        'Tanggal Utama': submit.fillna(schedule), 'NOP Tiket': nop,
    })[ok]
    out.attrs['tanpa_submit'] = int(submit[ok].isna().sum())
    return out
