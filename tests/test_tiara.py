"""Jalankan: python -m pytest tests"""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tiara  # noqa: E402

NOW = pd.Timestamp('2026-12-30 08:00:00')
BASE = {'TIARA Ticket Number': 'TSF1', 'iWFM Ticket Number': 'TS-20261229-00000001', 'Site ID': 'S1', 'Site Name': 'Site',
        'Ticket Status': 'Closed', 'NOP': 'NOP X', 'Assigned Group': 'G', 'Created Time': '2026-12-29 08:00:00',
        'PIC Take Over Ticket': 'Budi', 'Take Over Time': '-', 'Check In Time': '-', 'Submitted Time': '-',
        'Cleared Time': '-', 'SLA End Time': '2026-12-29 20:00:00'}


def load(*rows, name='x-20261230080000-1.csv', sep=','):
    df = pd.DataFrame([{**BASE, 'TIARA Ticket Number': f'T{i}', **r} for i, r in enumerate(rows)])
    return tiara.read_tiara(df.to_csv(index=False, sep=sep).encode('utf-8-sig'), name)


def test_source_from_iwfm_not_tiara_number():
    t, info = tiara.combine([load(
        {'TIARA Ticket Number': 'TSF1', 'iWFM Ticket Number': 'FNA-20261224-00000235'},
        {'TIARA Ticket Number': 'BPS1', 'iWFM Ticket Number': 'TS-2026-000001848459'},
        {'TIARA Ticket Number': 'BPS2', 'iWFM Ticket Number': '-'})])
    assert dict(zip(t['No TIARA'], t['Source'])) == {'TSF1': 'FNA', 'BPS1': 'TS'}
    assert info['tidak_valid'] == 1


def test_kpi_needs_real_checkin_and_person():
    t, _ = tiara.combine([load(
        {'iWFM Ticket Number': 'TS-1', 'Check In Time': '2026-12-29 09:00:00'},
        {'iWFM Ticket Number': 'TS-2', 'Check In Time': '1970-01-01 07:00:00'},
        {'iWFM Ticket Number': 'TS-3', 'Check In Time': '2026-12-29 09:00:00', 'PIC Take Over Ticket': 'SWFM - System'},
        {'iWFM Ticket Number': 'TS-4', 'Take Over Time': '2026-12-29 09:00:00'})])
    assert list(tiara.kpi_rows(t)['Ticket ID']) == ['TS-1']
    c = tiara.add_control(t, NOW).set_index('Ticket ID')['Temuan']
    assert 'Jam check-in rusak' in c['TS-2'] and 'Check-in tanpa nama PIC' in c['TS-3']
    assert 'Selesai tanpa check-in' in c['TS-4']


def test_duplicate_iwfm_counted_once_and_latest_export_wins():
    old = load({'Ticket Status': 'New', 'TIARA Ticket Number': 'A'}, name='x-20261229080000-1.csv')
    new = load({'TIARA Ticket Number': 'A', 'Check In Time': '2026-12-29 09:00:00'},
               {'TIARA Ticket Number': 'B', 'Ticket Status': 'New'})
    t, info = tiara.combine([old, new])
    assert len(t) == 1 and t['Check In'].notna().all()
    assert info['terulang'] == 1 and info['duplikat'] == 1


def test_actions_and_priority():
    o = {'Ticket Status': 'In Progress'}
    t, _ = tiara.combine([load(
        {'iWFM Ticket Number': 'TS-1', 'Ticket Status': 'New', 'SLA End Time': '2026-12-30 09:00:00'},
        {'iWFM Ticket Number': 'TS-2', **o, 'Take Over Time': '2026-12-29 09:00:00'},
        {'iWFM Ticket Number': 'TS-3', **o, 'Take Over Time': '2026-12-29 09:00:00', 'Check In Time': '2026-12-29 10:00:00'},
        {'iWFM Ticket Number': 'TS-4', 'Ticket Status': 'Assigned', 'Cleared Time': '2026-12-29 10:00:00'},
        {'iWFM Ticket Number': 'TS-5'})])
    q = tiara.action_queue(tiara.add_control(t, NOW)).set_index('Ticket ID')
    assert q['Tindakan'].to_dict() == {'TS-1': tiara.ACT_TAKE, 'TS-2': tiara.ACT_CHECKIN,
                                       'TS-3': tiara.ACT_SUBMIT, 'TS-4': tiara.ACT_CLOSE}
    assert q.loc['TS-1', 'Prioritas'] == tiara.SLA_SOON and q.loc['TS-2', 'Prioritas'] == tiara.SLA_LATE


def test_excel_resaved_csv_day_first():
    t = load({'Check In Time': '07/12/2026 8:26'}, sep=';')
    assert t['Check In'].iloc[0] == pd.Timestamp('2026-12-07 08:26')


def test_wrong_file_rejected():
    with pytest.raises(tiara.TiaraFormatError):
        tiara.read_tiara(b'No,Ticket\n1,TS-1\n', 'swfm.csv')
