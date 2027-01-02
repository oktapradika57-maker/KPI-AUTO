"""Salinan tiket FME ke Google Sheet, tab "Tiketing FME L": satu baris per nomor tiket.

Yang disalin hanya tiket BPS, TS, dan FNA yang dipegang orang lapangan (ada PIC); tiket yang selesai lewat sistem tetap di Supabase.
Baris dicari dari nomor tiketnya: yang sudah ada diperbarui di tempat, yang baru ditambah di bawah. Tidak ada baris yang dihapus,
dan kolom di kanan "Data Per" (mis. Catatan) milik tim, tidak pernah ditulis aplikasi. Modul ini tanpa Streamlit supaya mudah diuji.
"""
import os
import json
import re

import arsip
import tiara

VERSI_BERKAS = os.path.getmtime(__file__)     # dipakai app.py untuk mengenali modul lama setelah pembaruan

SHEET = 'https://docs.google.com/spreadsheets/d/1Fi3PqUAt9oudqayelLA3eglRROyJ9nrw5kN-o1_elQQ/edit#gid=267177943'
TAB = 'Tiketing FME L'
MULAI = '2027-01-01'
JUDUL = 'MONITORING TIKET FME (BPS, TS, FNA)'
KOLOM = {'periode': 'Periode', 'nomor': 'Nomor Tiket', 'no_tiara': 'No TIARA', 'sumber': 'Jenis', 'nop': 'NOP', 'site_id': 'Site ID', 'site_name': 'Site Name',
         'pic': 'PIC', 'status': 'Status', 'dibuat': 'Dibuat', 'take_over': 'Take Over', 'check_in': 'Check In', 'submit': 'Submit', 'posisi_data': 'Data Per'}
WAKTU = ('dibuat', 'take_over', 'check_in', 'submit', 'posisi_data')
AKHIR = chr(ord('A') + len(KOLOM) - 1)      # huruf kolom terakhir milik aplikasi


class SalinanError(RuntimeError):
    """Google Sheet gagal ditulis; pesannya aman ditampilkan."""


def baris(r):
    """Isi satu baris, semuanya teks supaya bisa dibandingkan dengan isi sheet."""
    r = {**r, 'periode': str(r.get('dibuat') or '')[:7]}
    return [str(r.get(c) or '').replace('T', ' ')[:16] if c in WAKTU else str(r.get(c) or '') for c in KOLOM]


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


def susun(lama, rows):
    """(ubah, tambah) dari isi sheet sekarang. ubah = {nomor baris: isi}; baris yang isinya sama tidak ditulis ulang."""
    kolom = list(KOLOM.values())
    if not any(any(str(c).strip() for c in r) for r in lama):
        ubah, letak = {1: [JUDUL], 2: kolom + ['Catatan']}, {}
    elif len(lama) < 2 or [str(c).strip() for c in lama[1][:len(kolom)]] != kolom:
        raise SalinanError(f'judul kolom pada tab {TAB} berubah; kembalikan baris 2 seperti semula')
    else:
        ubah, letak = {}, {}
        for i, r in enumerate(lama[2:], 3):
            if len(r) > 1 and str(r[1]).strip(): letak.setdefault(arsip.kunci(r[1]), i)
    tambah = []
    for r in sorted({r['kunci_utama']: r for r in rows}.values(), key=lambda r: (str(r.get('dibuat') or ''), r['nomor'])):
        isi, i = baris(r), letak.get(arsip.kunci(r['nomor']))
        if i is None:
            tambah.append(isi)
        else:
            ada = [str(c) for c in lama[i - 1][:len(kolom)]]
            ada += [''] * (len(kolom) - len(ada))
            if isi[-1] >= ada[-1] and isi != ada: ubah[i] = isi
    return ubah, tambah


def tulis(ss, store, hari_ini):
    """Perbarui tab. Mengembalikan (jumlah baris baru, jumlah baris diperbarui)."""
    rows = [r for r in store.tiket(MULAI, hari_ini, hanya_pic=True) if r['sumber'] in tiara.TIARA_SOURCES]
    try:
        tab = {w.title: w for w in ss.worksheets()}.get(TAB)
        if tab is None: raise SalinanError(f'tab {TAB} tidak ditemukan')
        lama = tab.get(f'A1:{AKHIR}{tab.row_count}')
        ubah, tambah = susun(lama, rows)
        kirim = [{'range': f'A{i}', 'values': [v]} for i, v in ubah.items()]
        if tambah:
            mulai = max(len(lama), 2) + 1
            if tab.row_count < mulai + len(tambah) - 1: tab.resize(rows=mulai + len(tambah) - 1)
            kirim.append({'range': f'A{mulai}', 'values': tambah})
        if kirim: tab.batch_update(kirim, value_input_option='RAW')
    except SalinanError:
        raise
    except Exception as e:
        kode = getattr(getattr(e, 'response', None), 'status_code', None)
        raise SalinanError('sheet hanya bisa dilihat, ubah izinnya menjadi Editor' if kode == 403 else 'Google Sheet sedang tidak bisa ditulis') from None
    return len(tambah), len([i for i in ubah if i > 2])
