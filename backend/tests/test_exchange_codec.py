import unittest

from app.exchange_codec import build_pdf, build_xlsx, build_xer, parse_xlsx, parse_xer


SAMPLE_WBS = [
    {'id': 'w1', 'code': '1', 'name': 'Подготовительные работы', 'parent_id': None},
]

SAMPLE_TASKS = [
    {
        'id': 't1',
        'code': 'A-1',
        'title': 'Разбивка оси пути',
        'wbs_id': 'w1',
        'section': 'ПК 100–105',
        'start_date': '2026-06-01',
        'end_date': '2026-06-05',
        'duration_days': 5,
        'predecessor_links': [],
        'unit': 'м',
        'volume': 500,
        'actual_volume': 250,
        'progress_pct': 50,
        'pk_start': 10000,
        'pk_end': 10500,
    },
    {
        'id': 't2',
        'code': 'A-2',
        'title': 'Устройство земляного полотна',
        'wbs_id': 'w1',
        'section': 'ПК 100–105',
        'start_date': '2026-06-06',
        'end_date': '2026-06-15',
        'duration_days': 10,
        'predecessor_links': [{'predecessor_id': 't1', 'kind': 'SS', 'lag_days': 2}],
        'unit': 'м3',
        'volume': 1200,
        'actual_volume': 0,
        'progress_pct': 0,
        'pk_start': 10000,
        'pk_end': 10500,
    },
]


class ExchangeCodecTest(unittest.TestCase):
    def test_xlsx_roundtrip(self):
        raw = build_xlsx('Демо объект', SAMPLE_TASKS, SAMPLE_WBS, template=True)
        parsed = parse_xlsx(raw, {'A-1'})
        self.assertEqual(parsed['errors'], [])
        self.assertEqual(parsed['total_rows'], 2)
        self.assertEqual(parsed['create_count'], 1)
        self.assertEqual(parsed['update_count'], 1)
        self.assertEqual(parsed['works'][1]['links'], [{'code': 'A-1', 'kind': 'SS', 'lag_days': 2}])

    def test_xer_roundtrip(self):
        raw = build_xer('p1', 'Демо объект', '2026-06-01', SAMPLE_TASKS, SAMPLE_WBS)
        parsed = parse_xer(raw, set())
        self.assertEqual(parsed['errors'], [])
        self.assertEqual(parsed['total_rows'], 2)
        self.assertEqual(parsed['works'][1]['links'], [{'code': 'A-1', 'kind': 'SS', 'lag_days': 2}])

    def test_pdf_builds_nonempty(self):
        raw = build_pdf('Демо объект', 'ИД-0', SAMPLE_TASKS, {'t1'})
        self.assertTrue(raw.startswith(b'%PDF'))
        self.assertGreater(len(raw), 1000)
