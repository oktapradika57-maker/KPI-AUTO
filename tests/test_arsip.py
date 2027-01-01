"""Jalankan: python -m pytest tests"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pandas as pd
import pytest

import test_tiara
from test_tiara import load
import arsip
import tiara

NOW = pd.Timestamp('2026-12-30 08:00:00')


def test_all_statuses_and_every_tiara_number_kept():
    a = load({'TIARA Ticket Number': 'TSF000000000001', 'iWFM Ticket Number': 'FNA-20261224-00000235', 'Ticket Status': 'New'},
             {'TIARA Ticket Number': 'TSF000000000002', 'iWFM Ticket Number': 'FNA-20261224-00000235', 'Check In Time': '2026-12-29 09:00:00'},
             {'TIARA Ticket Number': 'BPS000000000003', 'iWFM Ticket Number': '-', 'Ticket Status': 'Cancelled'})
    rows, unggah = arsip.dari_tiara([a])
    rows = {r['kunci_utama']: r for r in rows}
    assert rows['FNA2026122400000235']['kunci'] == ['FNA2026122400000235', 'TSF000000000001', 'TSF000000000002']
    assert rows['FNA2026122400000235']['check_in'] == '2026-12-29T09:00:00' and rows['FNA2026122400000235']['take_over'] is None
    assert rows['BPS000000000003']['status'] == 'Cancelled'
    assert unggah == [{'sumber': 'FNA', 'nop': ['NOP X'], 'site': ['S1'], 'tgl_awal': '2026-12-29', 'tgl_akhir': '2026-12-29',
                       'posisi_data': '2026-12-30T08:00:00', 'jumlah': 2}]
    json.dumps([list(rows.values()), unggah], allow_nan=False)


def test_pm_keeps_unsubmitted():
    csv = b'Ticket No,Site,Site Name,Status,Submitted Date,PIC\nPMS-202612-000000004574,KKP005,ANJIR,Open,-,-\nTotal,,,,,\n'
    rows, unggah = arsip.dari_pm(csv, 'pm.csv', NOW)
    assert [(r['kunci_utama'], r['status'], r['submit'], r['pic']) for r in rows] == [('PMS202612000000004574', 'Open', None, None)]
    assert unggah[0]['posisi_data'] == '2026-12-30T08:00:00'
    json.dumps(rows, allow_nan=False)
    with pytest.raises(arsip.ArsipError): arsip.dari_pm(b'a,b\n1,2\n', 'x.csv', NOW)


def test_maintenance_export_both_numbers_and_unfinished():
    from test_maintenance import BASE
    df = pd.DataFrame([{**BASE, 'Status : Code': 'NEW', 'Assignee : Name': '-', 'Field Submit Time': '-'},
                       {**BASE, 'Ticket : Ticket Number': 'PMG9', 'Ticket : Ref Number 2': 'PMG-20261204-00000009'}])
    rows, unggah = arsip.dari_pm(df.to_csv(index=False).encode(), 'MAINTENANCE_20261230080000.csv', NOW)
    assert [(r['kunci'], r['sumber'], r['status'], r['pic']) for r in rows] == [
        (['PMS1', 'PMS2026120400000001'], 'PMS', 'NEW', None), (['PMG2026120400000009', 'PMG9'], 'PMG', 'SUBMITTED', 'Budi Santoso')]
    assert rows[1]['nop'] == 'NOP PANGKALAN BUN' and {u['sumber'] for u in unggah} == {'PMS', 'PMG'}
    json.dumps([rows, unggah], allow_nan=False)


def test_store_order_and_errors():
    calls, status = [], [201]

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            calls.append((self.path.split('/')[-1], len(body)))
            self.send_response(status[0]); self.send_header('Content-Length', '0'); self.end_headers()

        def log_message(self, *a): pass

    srv = HTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    s = arsip.Store(f'http://127.0.0.1:{srv.server_port}', 'k')
    s.simpan([{'a': 1}] * 501, [{'b': 1}])
    assert calls == [('tiket_tiara?on_conflict=kunci_utama', 500), ('tiket_tiara?on_conflict=kunci_utama', 1), ('unggah_tiara', 1)]
    calls.clear(); status[0] = 500
    with pytest.raises(arsip.ArsipError): s.simpan([{'a': 1}], [{'b': 1}])
    assert calls == [('tiket_tiara?on_conflict=kunci_utama', 1)]    # rentang tidak dicatat bila tiket gagal
    srv.shutdown()


def test_app_saves_uploaded_export(monkeypatch):
    import test_tim
    saved = {}
    monkeypatch.chdir(test_tim.ROOT)
    monkeypatch.setattr(arsip.Store, 'riwayat', lambda self: [{'sumber': 'BPS', 'nop': ['NOP X'], 'posisi_data': '2026-11-28T08:00:00'}])
    monkeypatch.setattr(arsip.Store, 'pembanding', lambda self, tiket: [])
    monkeypatch.setattr(arsip.Store, 'tiket', lambda self, a, b: saved.get('tiket', []))
    monkeypatch.setattr(arsip.Store, 'simpan', lambda self, tiket, unggah: saved.update(tiket=tiket, unggah=unggah))
    monkeypatch.setattr(test_tim.tim.Store, 'load', lambda self: (0, None))
    at = test_tim.open_app(('http://127.0.0.1:9', []))
    df = pd.DataFrame([{**test_tiara.BASE, 'iWFM Ticket Number': 'BPS-20261229-00000001'}])
    next(u for u in at.file_uploader if 'Export Tiara' in u.label).set_value([('BPS-20261230081308-1.csv', df.to_csv(index=False).encode(), 'text/csv')]).run()
    assert not [b for b in at.button if b.label == 'Simpan tiket']      # terkunci sebelum PIN diisi
    [t for t in at.text_input if t.label == 'PIN admin'][-1].input('rahasia1')
    test_tim.click(at, 'Buka')
    test_tim.click(at, 'Simpan tiket')
    assert not at.exception and [t['kunci_utama'] for t in saved['tiket']] == ['BPS2026122900000001'] and saved['unggah'][0]['jumlah'] == 1
    assert any('1 tiket baru' in m.value and 'Ada tanggal terlewat' in m.value for m in at.markdown)


def test_saved_tickets_open_from_sidebar(monkeypatch):
    import test_tim
    today = pd.Timestamp.now(tz='Asia/Jakarta').strftime('%Y-%m-%d')
    a = load({'iWFM Ticket Number': 'BPS-20261231-00000001', 'Check In Time': f'{today} 00:00:01', 'Created Time': f'{today} 00:00:00', 'PIC Take Over Ticket': 'Budi'})
    monkeypatch.chdir(test_tim.ROOT)
    monkeypatch.setattr(arsip.Store, 'tiket', lambda self, x, y: arsip.dari_tiara([a])[0])
    monkeypatch.setattr(arsip.Store, 'riwayat', lambda self: [])
    monkeypatch.setattr(test_tim.tim.Store, 'load', lambda self: (0, None))
    at = test_tim.open_app(('http://127.0.0.1:9', []), SHEET_TIKET='abc')
    assert not any('1 baris valid' in m.value for m in at.markdown)
    next(t for t in at.text_input if t.label == 'PIN').input('rahasia1')
    test_tim.click(at, 'Buka data')
    assert not at.exception and any('1 baris valid' in m.value for m in at.markdown)


def test_archive_gives_same_kpi_and_reupload_never_doubles():
    a = load({'iWFM Ticket Number': 'BPS-20261201-00000001', 'Check In Time': '2026-12-01 09:00:00', 'Take Over Time': '2026-12-01 08:30:00', 'PIC Take Over Ticket': 'Budi'},
             {'TIARA Ticket Number': 'B2', 'iWFM Ticket Number': 'BPS-20261202-00000002', 'Ticket Status': 'New', 'PIC Take Over Ticket': 'SWFM - System'})
    rows, _ = arsip.dari_tiara([a])
    kembali = arsip.ke_tiara(json.loads(json.dumps(rows)))
    langsung = tiara.combine([a])[0]
    for frames in ([kembali], [a, kembali]):
        t = tiara.combine(frames)[0]
        pd.testing.assert_frame_equal(tiara.kpi_rows(t).reset_index(drop=True), tiara.kpi_rows(langsung).reset_index(drop=True), check_dtype=False)
        now = pd.Timestamp('2026-12-30 08:00:00')
        x, y = (tiara.add_control(z, now).set_index('Ticket ID').sort_index() for z in (t, langsung))
        assert x[['Tindakan', 'Prioritas', 'Temuan', 'Grup']].astype(str).equals(y[['Tindakan', 'Prioritas', 'Temuan', 'Grup']].astype(str))


def test_summary_and_gap():
    b = dict(status='New', pic=None, site_id='S1', take_over=None, check_in=None, submit=None, posisi_data='2026-12-30T08:00:00')
    baru = [dict(b, kunci_utama='A'), dict(b, kunci_utama='B', status='Closed'), dict(b, kunci_utama='C'), dict(b, kunci_utama='D', posisi_data='2026-12-01T08:00:00')]
    assert arsip.ringkas(baru, [dict(b, kunci_utama=k) for k in 'BCD']) == dict(baru=1, berubah=1, tetap=1, usang=1)
    u = lambda awal: [{'sumber': 'BPS', 'nop': ['N'], 'tgl_awal': awal}]
    lama = [{'sumber': 'BPS', 'nop': ['N'], 'posisi_data': '2026-12-28T08:00:00'}]
    assert arsip.celah(u('2026-12-01'), lama) == [] == arsip.celah(u('2027-01-01'), []) and len(arsip.celah(u('2027-01-01'), lama)) == 1


def test_archive_pm_counts_only_done():
    r = dict(sumber='PMS', nomor='PMS-202612-000000004574', site_id='KKP005', site_name='A', pic='Budi', status='SUBMITTED', submit=None, dibuat='2026-12-05T00:00:00', nop='N')
    d = arsip.ke_pm([r, dict(r, status='NEW'), dict(r, pic=None), dict(r, sumber='BPS')])
    assert list(d['Tanggal Utama']) == ['2026-12-05T00:00:00'] and arsip.ke_pm([]).empty


class Tab:
    def __init__(self, title, rows): self.title, self.row_count, self.isi = title, rows, {}
    def freeze(self, rows): pass
    def resize(self, rows): self.row_count = rows; self.isi = {k: v for k, v in self.isi.items() if k <= rows}
    def update(self, range_name, values, value_input_option):
        awal = int(range_name[1:])
        assert awal + len(values) - 1 <= self.row_count
        self.isi.update({awal + i: v for i, v in enumerate(values)})


class Buku:
    def __init__(self): self.tabs = []
    def worksheets(self): return self.tabs
    def add_worksheet(self, title, rows, cols): self.tabs.append(Tab(title, rows)); return self.tabs[-1]


def test_sheet_copy_has_one_row_per_ticket_after_repeated_pulls(monkeypatch):
    """Tarikan tgl 1 jam 8, tgl 1 siang, lalu tgl 2 dari tanggal 1: tiket yang sama tetap satu baris dengan status terakhir."""
    import salinan
    monkeypatch.setattr(salinan, 'POTONG', 2)
    db = {}
    class S:
        def tiket(self, a, b): return list(db.values())
    def simpan(buku, jam, *isi):
        rows = [dict(kunci_utama=k, nomor=k, sumber='BPS', status=s, dibuat=d, posisi_data=jam) for k, s, d in isi]
        db.update({r['kunci_utama']: r for r in rows})
        return salinan.tulis(buku, S(), rows)
    b, A = Buku(), ('A', 'New', '2027-01-01T07:00:00')
    assert simpan(b, '2027-01-01T08:00:00', A) == {'2027-01': 1}
    simpan(b, '2027-01-01T13:00:00', ('A', 'In Progress', A[2]), ('B', 'New', '2027-01-01T12:00:00'))
    n = simpan(b, '2027-01-02T08:00:00', ('A', 'Closed', A[2]), ('B', 'Closed', '2027-01-01T12:00:00'), ('C', 'New', '2027-01-02T07:00:00'), ('D', 'New', '2026-12-31T07:00:00'))
    assert n == {'2026-12': 1, '2027-01': 3}
    isi = [t for t in b.tabs if t.title == 'Tiket 2027-01'][0].isi
    assert [(r[0], r[7], r[12]) for r in list(isi.values())[1:]] == [('C', 'New', '2027-01-02 08:00'), ('B', 'Closed', '2027-01-02 08:00'), ('A', 'Closed', '2027-01-02 08:00')]
    assert salinan.id_sheet('https://docs.google.com/spreadsheets/d/abc-1_X/edit#gid=0') == salinan.id_sheet('abc-1_X') == 'abc-1_X'
    with pytest.raises(salinan.SalinanError): salinan.buka('{rusak', 'x')
