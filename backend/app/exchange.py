"""Import and export endpoints for XLSX, PDF, and Primavera P6 XER."""
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy import delete, select

from .db import session
from .exchange_codec import build_pdf, build_xlsx, build_xer, parse_xlsx, parse_xer
from .models import Dependency, WbsNode, Work, uid
from .planner import get_schedule
from .project_calendars import resolve_calendar, working_calendar
from .revision_store import capture_revision
from .schedule_registry import REGISTRY_EDIT_ROLES, lock_registry, resolve_graph
from .security import current, membership
from .services import event, fail

router = APIRouter(prefix='/api/projects/{pid}/exchange', tags=['Импорт и экспорт'])


def _attachment_headers(filename: str, media_type: str) -> dict[str, str]:
    encoded = quote(filename)
    return {'Content-Disposition': f"attachment; filename*=UTF-8''{encoded}"}


@router.get('/export/xlsx')
def export_xlsx(pid: str, template: bool = False, graph: str | None = None,
                db=Depends(session), user=Depends(current)):
    data = get_schedule(pid, db=db, user=user, graph=graph)
    content = build_xlsx(data['project']['name'], data['tasks'], data.get('wbs', []), template=template)
    name = f"{data['project']['code']}{'-template' if template else ''}.xlsx"
    return Response(
        content=content,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers=_attachment_headers(name, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    )


@router.get('/export/pdf')
def export_pdf(pid: str, graph: str | None = None, db=Depends(session), user=Depends(current)):
    data = get_schedule(pid, db=db, user=user, graph=graph)
    crit = set(data.get('cpm', {}).get('critical_ids', []))
    content = build_pdf(data['project']['name'], data['project']['code'], data['tasks'], crit)
    name = f"{data['project']['code']}.pdf"
    return Response(
        content=content,
        media_type='application/pdf',
        headers=_attachment_headers(name, 'application/pdf'),
    )


@router.get('/export/xer')
def export_xer(pid: str, graph: str | None = None, db=Depends(session), user=Depends(current)):
    data = get_schedule(pid, db=db, user=user, graph=graph)
    content = build_xer(pid, data['project']['name'], data['project']['start_date'], data['tasks'], data.get('wbs', []))
    name = f"{data['project']['code']}.xer"
    return Response(
        content=content,
        media_type='text/plain; charset=utf-8',
        headers=_attachment_headers(name, 'text/plain; charset=utf-8'),
    )


def _has_cycle(edges: list[tuple[str, str]]) -> bool:
    adj: dict[str, list[str]] = {}
    for src, dst in edges:
        adj.setdefault(src, []).append(dst)
    state: dict[str, int] = {}

    def dfs(node: str) -> bool:
        st = state.get(node, 0)
        if st == 1:
            return True
        if st == 2:
            return False
        state[node] = 1
        for nxt in adj.get(node, []):
            if dfs(nxt):
                return True
        state[node] = 2
        return False

    return any(dfs(n) for n in list(adj.keys()))


def _apply_parsed_schedule(db, pid: str, graph: str | None, user, parsed: dict) -> dict:
    if parsed['errors']:
        fail('Файл содержит ошибки и не может быть применён', 422)
    existing_wbs = {
        node.code: node
        for node in db.scalars(select(WbsNode).where(WbsNode.project_id == pid, WbsNode.graph_id == graph, WbsNode.archived_at.is_(None)))
    }
    pos = len(existing_wbs)
    for item in parsed.get('wbs', []):
        if item['code'] not in existing_wbs:
            pos += 1
            node = WbsNode(id=uid(), project_id=pid, graph_id=graph, parent_id=None, code=item['code'], name=item['name'], position=pos)
            db.add(node)
            existing_wbs[item['code']] = node
    db.flush()
    for item in parsed.get('wbs', []):
        if item.get('parent_code') and item['parent_code'] in existing_wbs and item['code'] in existing_wbs:
            node = existing_wbs[item['code']]
            parent = existing_wbs[item['parent_code']]
            if node.id != parent.id:
                node.parent_id = parent.id

    existing_works = {
        w.code: w
        for w in db.scalars(select(Work).where(Work.project_id == pid, Work.graph_id == graph, Work.archived.is_(False)))
    }
    default_cal = resolve_calendar(db, pid, None)
    cal = working_calendar(default_cal)
    created = 0
    updated = 0

    for item in parsed['works']:
        start_dt = date.fromisoformat(item['start_date'])
        dur = int(item['duration_days'])
        if dur <= 0:
            end_dt = start_dt
        elif cal is not None:
            end_dt = date.fromordinal(cal.advance(start_dt.toordinal(), dur - 1))
        else:
            end_dt = start_dt + timedelta(days=dur - 1)
        wbs_id = existing_wbs[item['wbs_code']].id if item.get('wbs_code') and item['wbs_code'] in existing_wbs else None
        existing = existing_works.get(item['code'])
        if existing is None:
            row = Work(
                id=uid(),
                project_id=pid,
                graph_id=graph,
                code=item['code'],
                title=item['title'],
                wbs_id=wbs_id,
                calendar_id=default_cal.id if default_cal else None,
                section=item['section'],
                start_date=start_dt,
                end_date=end_dt,
                planned_duration_days=dur,
                unit=item['unit'],
                planned=Decimal(str(item['planned'])),
                start_m=item['start_m'],
                end_m=item['end_m'],
                linear=item['start_m'] is not None and item['end_m'] is not None,
            )
            db.add(row)
            existing_works[item['code']] = row
            created += 1
        else:
            existing.title = item['title']
            if wbs_id is not None:
                existing.wbs_id = wbs_id
            existing.section = item['section']
            existing.start_date = start_dt
            existing.end_date = end_dt
            existing.planned_duration_days = dur
            existing.unit = item['unit']
            existing.planned = Decimal(str(item['planned']))
            if item['start_m'] is not None:
                existing.start_m = item['start_m']
            if item['end_m'] is not None:
                existing.end_m = item['end_m']
            existing.version += 1
            updated += 1
    db.flush()

    imported_ids = {existing_works[item['code']].id for item in parsed['works']}
    if imported_ids:
        db.execute(delete(Dependency).where(Dependency.project_id == pid, Dependency.successor.in_(imported_ids)))
        for item in parsed['works']:
            succ = existing_works[item['code']]
            for link in item['links']:
                pred = existing_works.get(link['code'])
                if pred is not None and pred.id != succ.id:
                    db.add(Dependency(
                        project_id=pid,
                        predecessor=pred.id,
                        successor=succ.id,
                        kind=link['kind'],
                        lag_days=link['lag_days'],
                    ))
        db.flush()

    all_edges = [
        (d.predecessor, d.successor)
        for d in db.scalars(select(Dependency).join(Work, Work.id == Dependency.successor).where(
            Dependency.project_id == pid, Work.graph_id == graph, Work.archived.is_(False)
        ))
    ]
    if _has_cycle(all_edges):
        fail('Импорт создаёт циклическую зависимость между работами', 422)

    capture_revision(db, pid, graph, user, 'import', label=f"Импорт ({parsed['format'].upper()})")
    event(db, user, pid, f"Импорт графика ({parsed['format'].upper()})", None,
          after={'created': created, 'updated': updated})
    db.commit()
    return {'applied': True, 'format': parsed['format'], 'created': created, 'updated': updated}


@router.post('/import/xlsx')
async def import_xlsx(pid: str, apply: bool = Query(False), graph: str | None = None,
                      file: UploadFile = File(...), db=Depends(session), user=Depends(current)):
    membership(db, user, pid, ['Planner'] if graph is None else REGISTRY_EDIT_ROLES)
    lock_registry(db, pid, user)
    resolve_graph(db, pid, graph)
    content = await file.read()
    existing_codes = {
        w.code
        for w in db.scalars(select(Work).where(Work.project_id == pid, Work.graph_id == graph, Work.archived.is_(False)))
    }
    parsed = parse_xlsx(content, existing_codes)
    if not apply:
        return {
            'applied': False,
            'format': parsed['format'],
            'total_rows': parsed['total_rows'],
            'create_count': parsed['create_count'],
            'update_count': parsed['update_count'],
            'wbs_count': parsed['wbs_count'],
            'errors': parsed['errors'],
            'preview_rows': parsed['works'][:50],
        }
    return _apply_parsed_schedule(db, pid, graph, user, parsed)


@router.post('/import/xer')
async def import_xer(pid: str, apply: bool = Query(False), graph: str | None = None,
                     file: UploadFile = File(...), db=Depends(session), user=Depends(current)):
    membership(db, user, pid, ['Planner'] if graph is None else REGISTRY_EDIT_ROLES)
    lock_registry(db, pid, user)
    resolve_graph(db, pid, graph)
    content = await file.read()
    existing_codes = {
        w.code
        for w in db.scalars(select(Work).where(Work.project_id == pid, Work.graph_id == graph, Work.archived.is_(False)))
    }
    parsed = parse_xer(content, existing_codes)
    if not apply:
        return {
            'applied': False,
            'format': parsed['format'],
            'total_rows': parsed['total_rows'],
            'create_count': parsed['create_count'],
            'update_count': parsed['update_count'],
            'wbs_count': parsed['wbs_count'],
            'errors': parsed['errors'],
            'preview_rows': parsed['works'][:50],
        }
    return _apply_parsed_schedule(db, pid, graph, user, parsed)
