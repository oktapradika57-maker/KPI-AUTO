"""Salinan tiket tersimpan ke Google Sheet: satu tab per bulan, satu baris per tiket.

Isi tab selalu ditulis ulang dari Supabase, jadi unggahan berulang tidak pernah membuat baris dobel dan salinan yang gagal
pulih sendiri pada penyimpanan berikutnya. Modul ini tanpa Streamlit supaya mudah diuji.
"""
import json
import re

import pandas as pd

KOLOM = {'nomor': 'Nomor Tiket', 'no_tiara': 'No TIARA', 'sumber': 'Jenis', 'site_id': 'Site ID', 'site_name': 'Site Name', 'nop': 'NOP', 'pic': 'PIC',
         'status': 'Status', 'dibuat': 'Dibuat', 'take_over': 'Take Over', 'check_in': 'Check In', 'submit': 'Submit', 'posisi_data': 'Data Per'}
WAKTU = ('dibuat', 'take_over', 'check_in', 'submit', 'posisi_data')
POTONG = 5000


class SalinanError(RuntimeError):
    """Google Sheet gagal ditulis; pesannya aman ditampilkan."""


def bulan_tiket(r):
    """'2027-01' menurut waktu dibuat; tiket PM tanpa waktu itu memakai waktu submit."""
    return str(r.get('dibuat') or r.get('submit') or r.get('check_in') or '')[:7]


def isi_bulan(rows, bulan):
    """Baris tab satu bulan, tiket terbaru di atas."""
    pilih = {r['kunci_utama']: r for r in rows if bulan_tiket(r) == bulan}.values()
    pilih = sorted(pilih, key=lambda r: (str(r.get('dibuat') or ''), r['nomor']), reverse=True)
    return [list(KOLOM.values())] + [[str(r.get(c) or '').replace('T', ' ')[:16] if c in WAKTU else str(r.get(c) or '') for c in KOLOM] for r in pilih]


def id_sheet(teks):
    """Menerima link Google Sheet atau ID-nya."""
    m = re.search(r'/d/([\w-]+)', teks)
    return m.group(1) if m else teks.strip()


def buka(gcp_json, sheet):
    import gspread
    from google.oauth2.service_account import Credentials
    try:
        info = json.loads(gcp_json, strict=False)       # strict=False: baris baru pada private_key boleh ikut tertempel
        cred = Credentials.from_service_account_info(info, scopes=['https://www.googleapis.com/auth/spreadsheets'])
    except ValueError:
        raise SalinanError('isi GCP_JSON tidak utuh') from None
    try:
        return gspread.authorize(cred).open_by_key(id_sheet(sheet))
    except PermissionError:
        raise SalinanError(f"sheet belum dibagikan sebagai Editor ke {info.get('client_email', 'akun layanan')}") from None
    except Exception:
        raise SalinanError('sheet tidak bisa dibuka, periksa link dan izinnya') from None


def tulis(ss, store, tiket):
    """Tulis ulang tab tiap bulan yang ada di unggahan. Mengembalikan {bulan: jumlah tiket}."""
    hasil = {}
    for bulan in sorted({bulan_tiket(t) for t in tiket} - {''}):
        awal = pd.Timestamp(bulan + '-01')
        data = isi_bulan(store.tiket(awal, awal + pd.offsets.MonthEnd(0)), bulan)
        try:
            tab = {w.title: w for w in ss.worksheets()}.get(f'Tiket {bulan}')
            if tab is None:
                tab = ss.add_worksheet(title=f'Tiket {bulan}', rows=len(data), cols=len(KOLOM))
                tab.freeze(rows=1)
            elif tab.row_count < len(data):
                tab.resize(rows=len(data))
            for i in range(0, len(data), POTONG):
                tab.update(range_name=f'A{i + 1}', values=data[i:i + POTONG], value_input_option='RAW')
            if tab.row_count > len(data): tab.resize(rows=max(len(data), 2))     # sisa baris lama dibuang paling akhir
        except Exception as e:
            kode = getattr(getattr(e, 'response', None), 'status_code', None)
            raise SalinanError('sheet hanya bisa dilihat, ubah izinnya menjadi Editor' if kode == 403 else 'Google Sheet sedang tidak bisa ditulis') from None
        hasil[bulan] = len(data) - 1
    return hasil
