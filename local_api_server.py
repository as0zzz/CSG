import json
import re
import uuid
import time
from datetime import date, datetime, timedelta, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

START_DATE = date(2026, 11, 12)

# ── Определения работ с пикетажем (ПК 100–120 = 10000–12000 м) ──
DEFINITIONS = [
    ('01', 'Геодезическая разбивка участка', 2, [], 'Подготовка', 'м', 2000, 10000, 12000),
    ('02', 'Подготовка строительной площадки', 3, ['01'], 'Подготовка', 'м²', 10000, 10000, 10400),
    ('03', 'Разработка земляного полотна', 6, ['02'], 'Земляные работы', 'м³', 12000, 10000, 11200),
    ('04', 'Устройство водоотводных канав', 4, ['03'], 'Земляные работы', 'м', 2000, 10000, 11000),
    ('05', 'Укладка геотекстиля', 3, ['03', '04'], 'Земляные работы', 'м²', 12000, 10200, 11400),
    ('06', 'Отсыпка защитного слоя', 5, ['05'], 'Земляные работы', 'м³', 6000, 10400, 11600),
    ('07', 'Устройство балластной призмы', 4, ['06'], 'Верхнее строение пути', 'м³', 4500, 10600, 11800),
    ('08', 'Укладка рельсошпальной решётки', 5, ['07'], 'Верхнее строение пути', 'м', 2000, 10800, 12000),
    ('09', 'Сварка рельсовых стыков', 3, ['08'], 'Верхнее строение пути', 'шт', 40, 10800, 12000),
    ('10', 'Монтаж кабельных лотков', 4, ['06'], 'СЦБ и связь', 'м', 2000, 10000, 11000),
    ('11', 'Прокладка кабелей СЦБ и связи', 4, ['10'], 'СЦБ и связь', 'м', 2200, 10000, 11200),
    ('12', 'Выправка, подбивка и рихтовка пути', 3, ['09'], 'Верхнее строение пути', 'м', 2000, 10800, 12000),
    ('13', 'Контроль геометрии пути', 2, ['12'], 'Контроль и приёмка', 'м', 2000, 10800, 12000),
    ('14', 'Испытания СЦБ и связи', 2, ['11'], 'Контроль и приёмка', 'шт', 1, 10000, 11200),
    ('15', 'Исполнительная съёмка и приёмка участка', 3, ['13', '14'], 'Контроль и приёмка', 'м', 2000, 10000, 12000),
]

# ── Прогресс (демо-данные: первые 8 работ частично/полностью завершены) ──
DEMO_PROGRESS = {
    '01': 100, '02': 100, '03': 85, '04': 70, '05': 60,
    '06': 40, '07': 15, '08': 0, '09': 0, '10': 25,
    '11': 0, '12': 0, '13': 0, '14': 0, '15': 0,
}
DEMO_ACTUAL_VOLUMES = {
    '01': 2000, '02': 10000, '03': 10200, '04': 1400, '05': 7200,
    '06': 2400, '07': 675, '08': 0, '09': 0, '10': 500,
    '11': 0, '12': 0, '13': 0, '14': 0, '15': 0,
}
DEMO_COSTS = {
    '01': 180000, '02': 420000, '03': 1650000, '04': 540000, '05': 780000,
    '06': 1120000, '07': 1480000, '08': 2450000, '09': 620000, '10': 680000,
    '11': 890000, '12': 940000, '13': 260000, '14': 310000, '15': 290000,
}
DEMO_RESOURCES = {
    '01': ('Геодезисты', 1.0),
    '02': ('Механизация (ДТ/бульдозер)', 1.0),
    '03': ('Земляная бригада + экскаваторы', 1.0),
    '04': ('Земляная бригада + экскаваторы', 1.0),
    '05': ('Дорожно-строительная бригада', 1.0),
    '06': ('Механизация (ДТ/бульдозер)', 1.0),
    '07': ('Путевая бригада ВСП', 1.0),
    '08': ('Путевая бригада ВСП', 1.0),
    '09': ('Сварочно-рельсовая бригада', 1.0),
    '10': ('Бригада СЦБ и связи', 1.0),
    '11': ('Бригада СЦБ и связи', 1.0),
    '12': ('Путевая бригада ВСП', 1.0),
    '13': ('Лаборатория / Приёмка', 1.0),
    '14': ('Бригада СЦБ и связи', 1.0),
    '15': ('Лаборатория / Приёмка', 1.0),
}

tasks_by_code = {}
for code, title, duration, predecessors, section, unit, volume, pk_s, pk_e in DEFINITIONS:
    begin = max([tasks_by_code[p]['end_date_obj'] + timedelta(days=1) for p in predecessors], default=START_DATE)
    end = begin + timedelta(days=duration - 1)
    prog = DEMO_PROGRESS.get(code, 0)
    cost_plan = DEMO_COSTS.get(code, 300000)
    res_name, res_units = DEMO_RESOURCES.get(code, ('Общестрой', 1.0))
    tasks_by_code[code] = {
        'id': f't_{code}',
        'code': code,
        'title': title,
        'section': section,
        'start_date': begin.isoformat(),
        'end_date': end.isoformat(),
        'end_date_obj': end,
        'duration_days': duration,
        'predecessor_ids': [f't_{p}' for p in predecessors],
        'version': 1,
        'pk_start': pk_s,
        'pk_end': pk_e,
        'progress_pct': prog,
        'unit': unit,
        'volume': volume,
        'actual_volume': DEMO_ACTUAL_VOLUMES.get(code, 0),
        'cost_plan': cost_plan,
        'cost_actual': round(cost_plan * (prog / 100.0) * (1.06 if prog in (40, 60, 85) else 1.0)),
        'resource_name': res_name,
        'resource_units': res_units,
    }

TASKS = [dict(t) for t in tasks_by_code.values()]
for t in TASKS:
    t.pop('end_date_obj', None)

LINKS = []
for code, _, _, predecessors, _, _, _, _, _ in DEFINITIONS:
    for p in predecessors:
        LINKS.append({'id': f'l_{p}_{code}', 'from': f't_{p}', 'to': f't_{code}'})

PROJECT_ID = 'KSG-CONSTRUCTION'
PROJECT_INFO = {
    'id': PROJECT_ID,
    'code': PROJECT_ID,
    'name': 'Строительство железнодорожного пути · ПК 100–120',
    'description': 'Демонстрационный график строительства участка пути: земляное полотно, водоотвод, ВСП, СЦБ и приёмка.',
    'start_date': START_DATE.isoformat(),
    'end_date': '2026-12-25',
    'pk_start': 10000,
    'pk_end': 12000,
    'roles': ['Planner', 'ProjectAdmin']
}

SESSIONS = []
EVENTS = {}

# ── Алерты ──
def generate_alerts():
    alerts = []
    today = date.today()
    for t in TASKS:
        td = date.fromisoformat(t['end_date'])
        progress = t['progress_pct']
        # Просрочка: дата окончания в прошлом, но прогресс < 100%
        if td < today and progress < 100:
            alerts.append({
                'id': f'a_deadline_{t["code"]}',
                'level': 'critical',
                'kind': 'deadline',
                'task_id': t['id'],
                'message': f'Просрочена работа «{t["title"]}» (план: {t["end_date"]}, выполнено: {progress}%)',
                'created_at': today.isoformat(),
                'acknowledged': False,
            })
        # Отставание: прогресс значительно ниже ожидаемого
        start_d = date.fromisoformat(t['start_date'])
        if start_d <= today <= td:
            total = (td - start_d).days + 1
            elapsed = (today - start_d).days + 1
            expected_pct = min(100, int(elapsed / total * 100))
            if expected_pct - progress >= 20:
                alerts.append({
                    'id': f'a_delay_{t["code"]}',
                    'level': 'warning',
                    'kind': 'delay',
                    'task_id': t['id'],
                    'message': f'Отставание на «{t["title"]}»: ожидаемый прогресс {expected_pct}%, фактический {progress}%',
                    'created_at': today.isoformat(),
                    'acknowledged': False,
                })
        # Объёмное несоответствие
        if t['volume'] > 0 and t['actual_volume'] > 0:
            vol_pct = int(t['actual_volume'] / t['volume'] * 100)
            if progress >= 90 and vol_pct < 70:
                alerts.append({
                    'id': f'a_volume_{t["code"]}',
                    'level': 'warning',
                    'kind': 'progress',
                    'task_id': t['id'],
                    'message': f'Расхождение объёмов на «{t["title"]}»: прогресс {progress}%, но объём {vol_pct}% от плана',
                    'created_at': today.isoformat(),
                    'acknowledged': False,
                })
    return alerts

# ── Модули проекта ──
MODULES = [
    {
        'id': 'mod_ksg',
        'name': 'Контрольно-сетевой график (КСГ)',
        'kind': 'ksg',
        'enabled': True,
        'status': 'active',
        'config': {'gantt': True, 'network': True, 'cpm': True},
    },
    {
        'id': 'mod_blackbox',
        'name': 'Чёрный ящик (Запись поведения)',
        'kind': 'telemetry',
        'enabled': True,
        'status': 'active',
        'config': {'format': 'aksg.behavior.v1', 'buffer': 'IndexedDB'},
    },
    {
        'id': 'mod_cv',
        'name': 'Компьютерное зрение (CV)',
        'kind': 'cv',
        'enabled': False,
        'status': 'pending',
        'config': {'model': 'YOLOv8-railway', 'cameras': 0},
    },
    {
        'id': 'mod_gnss',
        'name': 'GNSS-трекинг техники',
        'kind': 'gnss',
        'enabled': False,
        'status': 'pending',
        'config': {'receivers': 0, 'protocol': 'NMEA'},
    },
    {
        'id': 'mod_reports',
        'name': 'Формирование отчётов',
        'kind': 'reports',
        'enabled': True,
        'status': 'active',
        'config': {'formats': ['PDF', 'XLSX']},
    },
]

# ── Плейбэк (история снимков) ──
SNAPSHOTS = []
def take_snapshot(action_label=""):
    SNAPSHOTS.append({
        'id': str(uuid.uuid4())[:8],
        'timestamp': time.time(),
        'action': action_label,
        'tasks': [dict(t) for t in TASKS],
    })
    if len(SNAPSHOTS) > 500:
        SNAPSHOTS.pop(0)

# Initial snapshot
take_snapshot("initial_load")


def get_schedule_response():
    return {
        'schema_version': 2,
        'project_id': PROJECT_ID,
        'project': {
            'id': PROJECT_ID,
            'name': PROJECT_INFO['name'],
            'code': PROJECT_INFO['code'],
            'start_date': PROJECT_INFO['start_date'],
            'pk_start': PROJECT_INFO['pk_start'],
            'pk_end': PROJECT_INFO['pk_end'],
        },
        'tasks': TASKS,
        'links': LINKS,
        'alerts': generate_alerts(),
        'modules': MODULES,
        'editable': True,
    }


class ApiHandler(BaseHTTPRequestHandler):
    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PATCH, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.send_header('Set-Cookie', 'session=demo-token; Path=/; HttpOnly; SameSite=Strict')
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PATCH, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.end_headers()

    def _read_body(self):
        length = int(self.headers.get('Content-Length', 0))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw)
        except Exception:
            return {}

    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        qs = parse_qs(url.query)

        if path == '/api/auth/me':
            self.send_json({'id': 'u_planner', 'name': 'Мария Соколова', 'email': 'planner@demo.local'})
            return

        if path == '/api/projects':
            self.send_json([PROJECT_INFO])
            return

        if path in (f'/api/projects/{PROJECT_ID}/schedule', '/api/projects/schedule'):
            self.send_json(get_schedule_response())
            return

        # Алерты
        if path == f'/api/projects/{PROJECT_ID}/alerts':
            self.send_json(generate_alerts())
            return

        # Модули
        if path == f'/api/projects/{PROJECT_ID}/modules':
            self.send_json(MODULES)
            return

        # Плейбэк / снимки
        if path == f'/api/projects/{PROJECT_ID}/playback/snapshots':
            result = [{'id': s['id'], 'timestamp': s['timestamp'], 'action': s['action']} for s in SNAPSHOTS]
            self.send_json(result)
            return

        m_snap = re.match(rf'^/api/projects/{PROJECT_ID}/playback/snapshots/([^/]+)', path)
        if m_snap:
            sid = m_snap.group(1)
            snap = next((s for s in SNAPSHOTS if s['id'] == sid), None)
            if snap:
                self.send_json(snap)
            else:
                self.send_json({'detail': 'Snapshot not found'}, 404)
            return

        if path.startswith(f'/api/projects/{PROJECT_ID}/recorder/sessions'):
            m = re.match(rf'^/api/projects/{PROJECT_ID}/recorder/sessions/([^/]+)/events', path)
            if m:
                sid = m.group(1)
                evs = EVENTS.get(sid, [])
                limit = int(qs.get('limit', [500])[0])
                self.send_json({'items': evs[:limit], 'total': len(evs)})
                return
            m_exp = re.match(rf'^/api/projects/{PROJECT_ID}/recorder/sessions/([^/]+)/export', path)
            if m_exp:
                sid = m_exp.group(1)
                lines = [json.dumps({'type': 'session', 'id': sid}, ensure_ascii=False)] + [
                    json.dumps(e, ensure_ascii=False) for e in EVENTS.get(sid, [])
                ]
                out = '\n'.join(lines).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/x-jsonlines; charset=utf-8')
                self.send_header('Content-Length', str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
            enriched_sessions = [
                {**s, 'event_count': len(EVENTS.get(s['id'], []))}
                for s in SESSIONS
            ]
            self.send_json(enriched_sessions)
            return

        self.send_json({'detail': 'Not Found'}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        body = self._read_body()

        if path == '/api/auth/login':
            self.send_json({'id': 'u_planner', 'name': 'Мария Соколова', 'email': 'planner@demo.local'})
            return

        if path == '/api/auth/logout':
            self.send_json({'ok': True})
            return

        # Обновить прогресс работы
        m_prog = re.match(rf'^/api/projects/{PROJECT_ID}/schedule/tasks/([^/]+)/progress', path)
        if m_prog:
            tid = m_prog.group(1)
            for t in TASKS:
                if t['id'] == tid:
                    t['progress_pct'] = min(100, max(0, int(body.get('progress_pct', t['progress_pct']))))
                    if 'actual_volume' in body:
                        t['actual_volume'] = body['actual_volume']
                    take_snapshot(f"progress:{tid}:{t['progress_pct']}%")
                    break
            self.send_json(get_schedule_response())
            return

        # Подтвердить алерт
        if path == f'/api/projects/{PROJECT_ID}/alerts/acknowledge':
            # Просто возвращаем ОК — в демо алерты генерируются динамически
            self.send_json({'ok': True})
            return

        # Создать новый модуль
        if path == f'/api/projects/{PROJECT_ID}/modules':
            new_mod = {
                'id': f'mod_{str(uuid.uuid4())[:6]}',
                'name': body.get('name', 'Новый модуль'),
                'kind': body.get('kind', 'custom'),
                'enabled': True,
                'status': 'active',
                'config': {'description': body.get('description', 'Пользовательский модуль')},
            }
            MODULES.append(new_mod)
            self.send_json(new_mod)
            return

        # Переключить модуль
        m_mod = re.match(rf'^/api/projects/{PROJECT_ID}/modules/([^/]+)/toggle', path)
        if m_mod:
            mid = m_mod.group(1)
            for m in MODULES:
                if m['id'] == mid:
                    m['enabled'] = not m['enabled']
                    m['status'] = 'active' if m['enabled'] else 'pending'
                    break
            self.send_json(MODULES)
            return

        if path.startswith(f'/api/projects/{PROJECT_ID}/recorder/sessions'):
            m = re.match(rf'^/api/projects/{PROJECT_ID}/recorder/sessions/([^/]+)/events', path)
            if m:
                sid = m.group(1)
                ev_list = body.get('events', [])
                if sid not in EVENTS:
                    EVENTS[sid] = []
                existing_ids = {e['id'] for e in EVENTS[sid] if 'id' in e}
                now_iso = datetime.now(timezone.utc).isoformat()
                for ev in ev_list:
                    ev_id = ev.get('id')
                    if ev_id and ev_id not in existing_ids:
                        existing_ids.add(ev_id)
                        EVENTS[sid].append({
                            'id': ev_id,
                            'origin': 'client',
                            'client_seq': ev.get('seq'),
                            'client_at': ev.get('at') or now_iso,
                            'received_at': now_iso,
                            'kind': ev.get('kind', 'ui.event'),
                            'action_id': ev.get('action_id'),
                            'payload': ev.get('payload') or {},
                            'observation': ev.get('observation') or {},
                            'result': ev.get('result') or {},
                        })
                ack = [e['id'] for e in ev_list if 'id' in e]
                self.send_json({'acknowledged': ack})
                return
            sid = body.get('id', 's_1')
            if not any(s['id'] == sid for s in SESSIONS):
                SESSIONS.insert(0, {
                    'id': sid,
                    'label': body.get('label', 'Рабочая сессия'),
                    'mode': body.get('mode', 'human'),
                    'created_at': datetime.now(timezone.utc).isoformat(),
                    'event_count': len(EVENTS.get(sid, [])),
                })
            self.send_json({'id': sid, 'ok': True})
            return

        if path in (f'/api/projects/{PROJECT_ID}/schedule/tasks',):
            new_code = body.get('code', str(len(TASKS) + 1).zfill(2))
            dur = int(body.get('duration_days', 3))
            s_date = body.get('start_date', START_DATE.isoformat())
            try:
                b_date = date.fromisoformat(s_date)
            except Exception:
                b_date = START_DATE
            e_date = b_date + timedelta(days=dur - 1)
            new_task = {
                'id': f't_{new_code}',
                'code': new_code,
                'title': body.get('title', 'Новая работа'),
                'section': body.get('section', 'Прочие'),
                'start_date': b_date.isoformat(),
                'end_date': e_date.isoformat(),
                'duration_days': dur,
                'predecessor_ids': body.get('predecessor_ids', []),
                'version': 1,
                'pk_start': body.get('pk_start', 10000),
                'pk_end': body.get('pk_end', 10100),
                'progress_pct': 0,
                'unit': body.get('unit', 'м'),
                'volume': body.get('volume', 0),
                'actual_volume': 0,
            }
            TASKS.append(new_task)
            take_snapshot(f"task.create:{new_code}")
            self.send_json(get_schedule_response())
            return

        if path in (f'/api/projects/{PROJECT_ID}/schedule/recalculate',):
            take_snapshot("schedule.recalculate")
            self.send_json(get_schedule_response())
            return

        self.send_json({'detail': 'Not Found'}, 404)

    def do_PUT(self):
        path = urlparse(self.path).path
        body = self._read_body()

        m = re.match(rf'^/api/projects/{PROJECT_ID}/schedule/tasks/([^/]+)', path)
        if m:
            tid = m.group(1)
            for t in TASKS:
                if t['id'] == tid:
                    for field in ('title', 'code', 'section', 'unit'):
                        if field in body:
                            t[field] = body[field]
                    for field in ('duration_days', 'pk_start', 'pk_end', 'progress_pct', 'volume', 'actual_volume'):
                        if field in body:
                            t[field] = int(body[field])
                    if 'start_date' in body:
                        t['start_date'] = body['start_date']
                    if 'predecessor_ids' in body:
                        t['predecessor_ids'] = body['predecessor_ids']
                    t['version'] = t.get('version', 1) + 1
                    try:
                        b_date = date.fromisoformat(t['start_date'])
                        t['end_date'] = (b_date + timedelta(days=t['duration_days'] - 1)).isoformat()
                    except Exception:
                        pass
                    take_snapshot(f"task.update:{tid}")
                    break
            self.send_json(get_schedule_response())
            return

        self.send_json({'detail': 'Not Found'}, 404)

    def do_PATCH(self):
        self.do_PUT()

    def log_message(self, format, *args):
        pass

if __name__ == '__main__':
    server = HTTPServer(('127.0.0.1', 8000), ApiHandler)
    print('Local API Server v2 running on http://127.0.0.1:8000')
    print('Features: Pickets, Progress, Alerts, Modules, Playback snapshots')
    server.serve_forever()
