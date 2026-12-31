"""Jalankan: python -m pytest tests"""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import maintenance  # noqa: E402

BASE = {'Ticket : Ticket Number': 'PMS1', 'Ticket : Ref Number 2': 'PMS-20261204-00000001', 'Status : Code': 'SUBMITTED',
        'Site ID': 'S1', 'Site Name': 'Site', 'TO : Name': 'TO KETAPANG', 'Schedule Date': '2026-12-10',
        'Assignee : Name': 'Budi Santoso', 'Field Submit Time': '2026-12-12 09:00:00'}


def rows(*items):
    return maintenance.kpi_rows(pd.DataFrame([{**BASE, **i} for i in items]))


def test_source_from_ticket_number_and_nop():
    r = rows({}, {'Ticket : Ticket Number': 'PMG1', 'Ticket : Ref Number 2': 'PMG-1'})
    assert r['Source'].tolist() == ['PMS', 'PMG'] and set(r['NOP Tiket']) == {'NOP PANGKALAN BUN'}


@pytest.mark.parametrize('status,n', [('CLOSED', 1), ('SUBMITTED', 1), ('NEW', 0), ('ASSIGNED', 0), ('IN_PROGRESS', 0), ('TAKEOUT', 0)])
def test_only_finished_tickets_count(status, n):
    assert len(rows({'Status : Code': status})) == n


def test_shifted_row_uses_person_name_and_schedule_date():
    r = rows({'Assignee : Name': 'fmc.reg8.x.budi', 'Field Submit Time': 'Budi Santoso'})
    assert r['Nama PIC'].tolist() == ['Budi Santoso']
    assert r['Tanggal Utama'].iloc[0] == pd.Timestamp('2026-12-10') and r.attrs['tanpa_submit'] == 1


def test_no_assignee_not_counted():
    assert rows({'Assignee : Name': '-'}).empty
