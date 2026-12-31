"""Jalankan: python -m pytest tests"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pandas as pd
import pytest

import test_tiara
from test_tiara import load
import arsip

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
    monkeypatch.setattr(arsip.Store, 'terakhir', lambda self: {'BPS': NOW})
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
