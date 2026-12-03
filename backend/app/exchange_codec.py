"""Pure codecs for XLSX, PDF, and Primavera P6 XER schedule exchange."""
from datetime import date, datetime, timedelta
from io import BytesIO
import os
import re
from typing import Any

from fpdf import FPDF
import openpyxl
from openpyxl.styles import Font, PatternFill

XLSX_HEADERS = [
    'Код',
    'Название',
    'ИСР',
    'Участок',
    'Дата начала',
    'Длительность, дн.',
    'Дата окончания',
    'Предшественники',
    'Ед. изм.',
    'План объём',
    'Прогресс, %',
    'Пикет от',
    'Пикет до',
]

LINK_TO_XER = {'FS': 'PR_FS', 'SS': 'PR_SS', 'FF': 'PR_FF', 'SF': 'PR_SF'}
XER_TO_LINK = {v: k for k, v in LINK_TO_XER.items()}
PREDECESSOR_RE = re.compile(r'^\s*([A-Za-zА-Яа-я0-9_.-]+)(?::(FS|SS|FF|SF))?(?:([+-]\d+))?\s*$')


def format_predecessors(links: list[dict], code_by_id: dict[str, str] | None = None) -> str:
    parts = []
    for link in links:
        code = link.get('code') or (code_by_id or {}).get(link.get('predecessor_id') or link.get('id') or '')
        if not code:
            continue
        kind = link.get('kind', 'FS')
        lag = int(link.get('lag_days', 0) or 0)
        suffix = '' if kind == 'FS' and lag == 0 else f':{kind}' + (f'{lag:+d}' if lag else '')
        parts.append(f'{code}{suffix}')
    return '; '.join(parts)


def parse_predecessors(raw: str | None) -> tuple[list[dict], str | None]:
    if not raw or not str(raw).strip():
        return [], None
    items = []
    for token in re.split(r'[;,]', str(raw)):
        token = token.strip()
        if not token:
            continue
        match = PREDECESSOR_RE.match(token)
        if not match:
            return [], f'Некорректный формат связи «{token}» (ожидается Код[:FS|SS|FF|SF][±дн])'
        code, kind, lag = match.groups()
        items.append({'code': code, 'kind': kind or 'FS', 'lag_days': int(lag) if lag else 0})
    return items, None


def build_xlsx(project_name: str, tasks: list[dict], wbs: list[dict], template: bool = False) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Работы'
    ws.append(XLSX_HEADERS)
    header_fill = PatternFill(start_color='1E3A5F', end_color='1E3A5F', fill_type='solid')
    header_font = Font(color='FFFFFF', bold=True)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font

    wbs_code_by_id = {node['id']: node['code'] for node in wbs}
    code_by_id = {t['id']: t['code'] for t in tasks}
    for t in tasks:
        ws.append([
            t['code'],
            t['title'],
            wbs_code_by_id.get(t.get('wbs_id'), ''),
            t.get('section', ''),
            t['start_date'],
            t['duration_days'],
            t['end_date'],
            format_predecessors(t.get('predecessor_links', []), code_by_id),
            t.get('unit', 'шт'),
            float(t.get('volume', 0) or 0),
            float(t.get('progress_pct', 0) or 0),
            t.get('pk_start'),
            t.get('pk_end'),
        ])

    for col in ws.columns:
        width = max(len(str(cell.value or '')) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(width + 3, 12), 42)

    ws_wbs = wb.create_sheet('ИСР')
    ws_wbs.append(['Код ИСР', 'Название', 'Родительский код'])
    for cell in ws_wbs[1]:
        cell.fill = header_fill
        cell.font = header_font
    for node in wbs:
        ws_wbs.append([node['code'], node['name'], wbs_code_by_id.get(node.get('parent_id'), '')])

    if template:
        ws_help = wb.create_sheet('Инструкция')
        ws_help.append(['Правила заполнения шаблона для импорта'])
        ws_help.append(['1. Обязательные столбцы: Код, Название, Дата начала (ГГГГ-ММ-ДД), Длительность, дн.'])
        ws_help.append(['2. Формат связей в столбце Предшественники: A-1; A-2:SS+2 (типы FS, SS, FF, SF).'])
        ws_help.append(['3. Существующие работы с тем же Кодом будут обновлены без изменения принятого факта.'])
        ws_help.append([f'Проект: {project_name}'])

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _parse_iso_date(raw: Any) -> date | None:
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if not raw:
        return None
    text = str(raw).strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def parse_xlsx(content: bytes, existing_codes: set[str]) -> dict:
    wb = openpyxl.load_workbook(BytesIO(content), data_only=True)
    ws = wb['Работы'] if 'Работы' in wb.sheetnames else wb.active
    rows_iter = list(ws.iter_rows(values_only=True))
    if not rows_iter:
        return {'format': 'xlsx', 'total_rows': 0, 'create_count': 0, 'update_count': 0,
                'errors': [{'row': 1, 'code': '', 'message': 'Файл пуст'}], 'works': [], 'wbs': []}

    header = [str(cell or '').strip() for cell in rows_iter[0]]
    col_idx = {name: i for i, name in enumerate(header)}
    if 'Код' not in col_idx or 'Название' not in col_idx:
        return {'format': 'xlsx', 'total_rows': 0, 'create_count': 0, 'update_count': 0,
                'errors': [{'row': 1, 'code': '', 'message': 'Отсутствуют обязательные столбцы «Код» и «Название»'}],
                'works': [], 'wbs': []}

    wbs_items = []
    if 'ИСР' in wb.sheetnames:
        for row_num, row in enumerate(list(wb['ИСР'].iter_rows(values_only=True))[1:], start=2):
            if not any(row):
                continue
            wcode = str(row[0] or '').strip()
            wname = str(row[1] or '').strip()
            parent = str(row[2] or '').strip() if len(row) > 2 and row[2] else None
            if wcode and wname:
                wbs_items.append({'code': wcode, 'name': wname, 'parent_code': parent})

    errors = []
    works = []
    seen_codes: set[str] = set()

    def cell_val(row, name):
        idx = col_idx.get(name)
        return row[idx] if idx is not None and idx < len(row) else None

    for row_num, row in enumerate(rows_iter[1:], start=2):
        if not any(row):
            continue
        code = str(cell_val(row, 'Код') or '').strip()
        title = str(cell_val(row, 'Название') or '').strip()
        if not code:
            errors.append({'row': row_num, 'code': '', 'message': 'Не указан код работы'})
            continue
        if code in seen_codes:
            errors.append({'row': row_num, 'code': code, 'message': f'Дубликат кода «{code}» в файле'})
            continue
        seen_codes.add(code)
        if not title:
            errors.append({'row': row_num, 'code': code, 'message': 'Не указано название работы'})
            continue
        start_dt = _parse_iso_date(cell_val(row, 'Дата начала'))
        if start_dt is None:
            errors.append({'row': row_num, 'code': code, 'message': 'Некорректная дата начала (ожидается ГГГГ-ММ-ДД)'})
            continue
        raw_dur = cell_val(row, 'Длительность, дн.')
        try:
            duration = int(float(raw_dur if raw_dur is not None else 1))
            if duration < 0 or duration > 3650:
                raise ValueError
        except (TypeError, ValueError):
            errors.append({'row': row_num, 'code': code, 'message': 'Некорректная длительность (0–3650 дн.)'})
            continue
        raw_vol = cell_val(row, 'План объём')
        try:
            planned = float(raw_vol) if raw_vol is not None and str(raw_vol).strip() != '' else 1.0
            if planned < 0:
                raise ValueError
        except (TypeError, ValueError):
            errors.append({'row': row_num, 'code': code, 'message': 'Некорректный плановый объём'})
            continue
        links, link_err = parse_predecessors(cell_val(row, 'Предшественники'))
        if link_err:
            errors.append({'row': row_num, 'code': code, 'message': link_err})
            continue
        pk_start = cell_val(row, 'Пикет от')
        pk_end = cell_val(row, 'Пикет до')
        works.append({
            'row': row_num,
            'code': code,
            'title': title,
            'wbs_code': str(cell_val(row, 'ИСР') or '').strip() or None,
            'section': str(cell_val(row, 'Участок') or '').strip() or 'Основные работы',
            'start_date': start_dt.isoformat(),
            'duration_days': duration,
            'links': links,
            'unit': str(cell_val(row, 'Ед. изм.') or '').strip() or 'шт',
            'planned': planned,
            'start_m': int(float(pk_start)) if pk_start not in (None, '') else None,
            'end_m': int(float(pk_end)) if pk_end not in (None, '') else None,
            'action': 'update' if code in existing_codes else 'create',
        })

    all_known = existing_codes | {w['code'] for w in works}
    for w in works:
        for link in w['links']:
            if link['code'] not in all_known:
                errors.append({'row': w['row'], 'code': w['code'],
                               'message': f"Не найден предшественник «{link['code']}»"})
            elif link['code'] == w['code']:
                errors.append({'row': w['row'], 'code': w['code'], 'message': 'Работа не может зависеть от самой себя'})

    return {
        'format': 'xlsx',
        'total_rows': len(works),
        'create_count': sum(1 for w in works if w['action'] == 'create'),
        'update_count': sum(1 for w in works if w['action'] == 'update'),
        'wbs_count': len(wbs_items),
        'errors': errors,
        'works': works,
        'wbs': wbs_items,
    }


def _find_cyrillic_font() -> str | None:
    candidates = [
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
        'C:/Windows/Fonts/arial.ttf',
        'C:/Windows/Fonts/DejaVuSans.ttf',
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def build_pdf(project_name: str, graph_name: str, tasks: list[dict], critical_ids: set[str]) -> bytes:
    pdf = FPDF(orientation='L', unit='mm', format='A4')
    pdf.set_auto_page_break(auto=True, margin=12)
    font_path = _find_cyrillic_font()
    if font_path:
        pdf.add_font('AppFont', '', font_path, uni=True)
        pdf.add_font('AppFont', 'B', font_path, uni=True)
        family = 'AppFont'
    else:
        family = 'Helvetica'

    pdf.add_page()
    pdf.set_font(family, 'B', 14)
    pdf.cell(0, 8, f'АКСГ · График работ: {project_name} ({graph_name})', ln=1)
    pdf.set_font(family, '', 9)
    done_count = sum(1 for t in tasks if (t.get('progress_pct') or 0) >= 100)
    pdf.cell(0, 6, f'Сформировано: {date.today().isoformat()}   |   Всего работ: {len(tasks)}   |   Завершено: {done_count}   |   Критических: {len(critical_ids)}', ln=1)
    pdf.ln(3)

    widths = [20, 92, 26, 26, 16, 18, 34, 41]
    headers = ['Код', 'Наименование работы', 'Начало', 'Окончание', 'Дн.', 'Прогр.', 'Участок', 'Объём']
    pdf.set_fill_color(30, 58, 95)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(family, 'B', 9)
    for w, h in zip(widths, headers):
        pdf.cell(w, 7, h, border=1, fill=True)
    pdf.ln()

    pdf.set_text_color(15, 23, 42)
    pdf.set_font(family, '', 8.5)
    for t in tasks:
        is_crit = t['id'] in critical_ids
        if is_crit:
            pdf.set_fill_color(254, 242, 242)
        else:
            pdf.set_fill_color(255, 255, 255)
        vol = f"{t.get('actual_volume', 0)}/{t.get('volume', 0)} {t.get('unit', '')}".strip()
        row_vals = [
            str(t['code'])[:10],
            str(t['title'])[:52],
            str(t['start_date']),
            str(t['end_date']),
            str(t['duration_days']),
            f"{t.get('progress_pct', 0)}%",
            str(t.get('section', ''))[:20],
            vol[:24],
        ]
        for w, val in zip(widths, row_vals):
            pdf.cell(w, 6.5, val, border=1, fill=True)
        pdf.ln()

    return bytes(pdf.output())


def build_xer(project_id: str, project_name: str, start_date: str, tasks: list[dict], wbs: list[dict]) -> bytes:
    lines = [
        f'ERMHDR\t20.12\t{date.today().isoformat()}\tProject\t\tAKSG\t\tUTF-8',
        '%T\tPROJECT',
        '%F\tproj_id\tproj_short_name\tplan_start_date',
        f'%R\t1\t{project_name[:40]}\t{start_date} 08:00',
    ]
    wbs_num: dict[str, int] = {}
    if wbs:
        lines.append('%T\tPROJWBS')
        lines.append('%F\twbs_id\tproj_id\twbs_short_name\twbs_name\tparent_wbs_id')
        for idx, node in enumerate(wbs, start=1):
            wbs_num[node['id']] = idx
        for idx, node in enumerate(wbs, start=1):
            parent_num = wbs_num.get(node.get('parent_id') or '', '')
            lines.append(f"%R\t{idx}\t1\t{node['code']}\t{node['name']}\t{parent_num}")

    lines.append('%T\tTASK')
    lines.append('%F\ttask_id\tproj_id\twbs_id\ttask_code\ttask_name\ttarget_drtn_hr_cnt\ttarget_start_date\ttarget_end_date\tphys_complete_pct')
    task_num: dict[str, int] = {}
    for idx, t in enumerate(tasks, start=1):
        task_num[t['id']] = idx
        w_id = wbs_num.get(t.get('wbs_id') or '', '')
        dur_hr = int(t['duration_days']) * 8
        pct = float(t.get('progress_pct', 0) or 0)
        lines.append(
            f"%R\t{idx}\t1\t{w_id}\t{t['code']}\t{t['title']}\t{dur_hr}\t{t['start_date']} 08:00\t{t['end_date']} 17:00\t{pct}"
        )

    lines.append('%T\tTASKPRED')
    lines.append('%F\ttask_pred_id\ttask_id\tpred_task_id\tproj_id\tpred_type\tlag_hr_cnt')
    pred_seq = 1
    for t in tasks:
        succ_num = task_num[t['id']]
        for link in t.get('predecessor_links', []):
            pred_id = link.get('predecessor_id') or link.get('id')
            if pred_id in task_num:
                xer_type = LINK_TO_XER.get(link.get('kind', 'FS'), 'PR_FS')
                lag_hr = int(link.get('lag_days', 0) or 0) * 8
                lines.append(f'%R\t{pred_seq}\t{succ_num}\t{task_num[pred_id]}\t1\t{xer_type}\t{lag_hr}')
                pred_seq += 1

    lines.append('%E')
    return ('\r\n'.join(lines) + '\r\n').encode('utf-8')


def parse_xer(content: bytes, existing_codes: set[str]) -> dict:
    text = content.decode('utf-8-sig', errors='replace')
    tables: dict[str, list[dict[str, str]]] = {}
    current_table: str | None = None
    fields: list[str] = []
    for raw_line in text.splitlines():
        if not raw_line.strip():
            continue
        parts = raw_line.split('\t')
        tag = parts[0]
        if tag == '%T':
            current_table = parts[1].strip() if len(parts) > 1 else None
            fields = []
            if current_table:
                tables.setdefault(current_table, [])
        elif tag == '%F':
            fields = [f.strip() for f in parts[1:]]
        elif tag == '%R' and current_table and fields:
            row = {fields[i]: (parts[i + 1] if i + 1 < len(parts) else '') for i in range(len(fields))}
            tables[current_table].append(row)

    if 'TASK' not in tables:
        return {'format': 'xer', 'total_rows': 0, 'create_count': 0, 'update_count': 0,
                'errors': [{'row': 1, 'code': '', 'message': 'В файле XER отсутствует таблица TASK'}],
                'works': [], 'wbs': []}

    wbs_by_xer_id = {}
    wbs_items = []
    for row in tables.get('PROJWBS', []):
        wid = row.get('wbs_id', '').strip()
        wcode = (row.get('wbs_short_name') or wid).strip()
        wname = (row.get('wbs_name') or wcode).strip()
        if wid and wcode:
            wbs_by_xer_id[wid] = wcode
            wbs_items.append({'xer_id': wid, 'code': wcode, 'name': wname, 'parent_xer': row.get('parent_wbs_id', '').strip()})
    for item in wbs_items:
        item['parent_code'] = wbs_by_xer_id.get(item.pop('parent_xer'), None)
        item.pop('xer_id', None)

    code_by_xer_task_id = {}
    for row in tables['TASK']:
        tid = row.get('task_id', '').strip()
        tcode = row.get('task_code', '').strip()
        if tid and tcode:
            code_by_xer_task_id[tid] = tcode

    preds_by_task_id: dict[str, list[dict]] = {}
    for row in tables.get('TASKPRED', []):
        tid = row.get('task_id', '').strip()
        pred_tid = row.get('pred_task_id', '').strip()
        pred_code = code_by_xer_task_id.get(pred_tid)
        if tid and pred_code:
            kind = XER_TO_LINK.get(row.get('pred_type', 'PR_FS').strip(), 'FS')
            try:
                lag_days = int(round(float(row.get('lag_hr_cnt') or 0) / 8))
            except ValueError:
                lag_days = 0
            preds_by_task_id.setdefault(tid, []).append({'code': pred_code, 'kind': kind, 'lag_days': lag_days})

    errors = []
    works = []
    seen = set()
    for idx, row in enumerate(tables['TASK'], start=1):
        code = row.get('task_code', '').strip()
        title = row.get('task_name', '').strip()
        if not code or not title:
            errors.append({'row': idx, 'code': code, 'message': 'В строке TASK отсутствуют task_code или task_name'})
            continue
        if code in seen:
            errors.append({'row': idx, 'code': code, 'message': f'Дубликат task_code «{code}»'})
            continue
        seen.add(code)
        start_dt = _parse_iso_date(row.get('target_start_date') or row.get('early_start_date'))
        if start_dt is None:
            errors.append({'row': idx, 'code': code, 'message': 'Некорректная дата начала в XER'})
            continue
        try:
            duration = max(0, int(round(float(row.get('target_drtn_hr_cnt') or 8) / 8)))
        except ValueError:
            duration = 1
        tid = row.get('task_id', '').strip()
        works.append({
            'row': idx,
            'code': code,
            'title': title,
            'wbs_code': wbs_by_xer_id.get(row.get('wbs_id', '').strip()),
            'section': 'Основные работы',
            'start_date': start_dt.isoformat(),
            'duration_days': duration,
            'links': preds_by_task_id.get(tid, []),
            'unit': 'шт',
            'planned': 1.0,
            'start_m': None,
            'end_m': None,
            'action': 'update' if code in existing_codes else 'create',
        })

    return {
        'format': 'xer',
        'total_rows': len(works),
        'create_count': sum(1 for w in works if w['action'] == 'create'),
        'update_count': sum(1 for w in works if w['action'] == 'update'),
        'wbs_count': len(wbs_items),
        'errors': errors,
        'works': works,
        'wbs': wbs_items,
    }
