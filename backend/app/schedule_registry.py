"""Registry for the primary graph and isolated planning alternatives."""
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import func, select

from .db import session
from .models import Project, ScheduleBaseline, ScheduleGraph, WbsNode, Work, now
from .schedule_copy import copy_wbs_nodes, copy_works
from .revision_store import capture_revision, seed_revision
from .schemas import Input
from .security import contractor_only, current, membership
from .services import dump, event, fail

router = APIRouter(prefix='/api/projects/{pid}/schedule-registry', tags=['Реестр КСГ'])
REGISTRY_EDIT_ROLES = ('Planner', 'ProjectAdmin')


class GraphAttributes(Input):
    name: str = Field(min_length=1, max_length=200)
    folder: str = Field(default='', max_length=150)
    description: str = Field(default='', max_length=1000)
    start_date: date = Field(ge=date(2000, 1, 1), le=date(2100, 1, 1))


class GraphUpdate(GraphAttributes):
    version: int = Field(ge=1)


class GraphArchive(Input):
    version: int = Field(ge=1)
    archived: bool


class GraphCopy(GraphAttributes):
    include_fact: bool = False


def graph_works(pid, graph_id=None):
    return select(Work).where(Work.project_id == pid, Work.graph_id == graph_id)


def graph_code(graph):
    return f'ИД-{graph.number}'


def frozen_graph_ids(pid):
    return select(ScheduleBaseline.frozen_graph_id).where(ScheduleBaseline.project_id == pid,
                                                          ScheduleBaseline.ended_at.is_(None))


def is_frozen_graph(db, pid, graph_id):
    return bool(graph_id and db.scalar(frozen_graph_ids(pid).where(ScheduleBaseline.frozen_graph_id == graph_id)))


def resolve_graph(db, pid, graph_id, *, edit=False):
    if graph_id is None:
        return None
    graph = db.scalar(select(ScheduleGraph).where(ScheduleGraph.id == graph_id, ScheduleGraph.project_id == pid))
    if graph is None:
        fail('График не найден в этом проекте', 404)
    if edit and graph.archived_at is not None:
        fail('График в архиве. Восстановите его для редактирования', 409)
    if edit and is_frozen_graph(db, pid, graph.id):
        fail('График зафиксирован как базовый план', 409)
    return graph


def lock_registry(db, pid, user, roles=REGISTRY_EDIT_ROLES):
    membership(db, user, pid, roles)
    return db.scalar(select(Project).where(Project.id == pid).with_for_update(key_share=True))


def graph_payload(graph, counts):
    return {**dump(graph), 'code': graph_code(graph), 'primary': False,
            'work_count': counts[0], 'forecast_start': counts[1], 'forecast_end': counts[2]}


def add_graph(db, pid, user, data):
    number = db.scalar(select(func.max(ScheduleGraph.number)).where(ScheduleGraph.project_id == pid)) or 0
    graph = ScheduleGraph(project_id=pid, author_id=user.id, number=number + 1,
                          **data.model_dump(exclude={'include_fact'}))
    db.add(graph)
    db.flush()
    return graph


def graph_ranges(db, pid, member=None):
    query = select(Work.graph_id, func.count(), func.min(Work.start_date), func.max(Work.end_date)).where(
        Work.project_id == pid, Work.archived.is_(False)).group_by(Work.graph_id)
    if member is not None and contractor_only(member):
        query = query.where(Work.contractor_id == member.contractor_id)
    return {row.graph_id: (row[1], row[2], row[3]) for row in db.execute(query)}


@router.get('')
def list_graphs(pid: str, db=Depends(session), user=Depends(current)):
    member = membership(db, user, pid)
    project = db.get(Project, pid)
    counts = graph_ranges(db, pid, member)
    count, start, end = counts.get(None, (0, None, None))
    primary = {'id': None, 'code': project.code, 'primary': True, 'name': project.name, 'folder': '',
               'description': project.description, 'start_date': project.start_date, 'archived_at': None,
               'work_count': count, 'forecast_start': start, 'forecast_end': end}
    graphs = db.scalars(select(ScheduleGraph).where(ScheduleGraph.project_id == pid,
                                                    ScheduleGraph.id.not_in(frozen_graph_ids(pid))).order_by(
        ScheduleGraph.folder, ScheduleGraph.number))
    return [primary, *(graph_payload(graph, counts.get(graph.id, (0, None, None))) for graph in graphs)]


@router.post('', status_code=201)
def create_graph(pid: str, data: GraphAttributes, db=Depends(session), user=Depends(current)):
    lock_registry(db, pid, user)
    graph = add_graph(db, pid, user, data)
    event(db, user, pid, 'Создан КСГ в реестре', graph)
    capture_revision(db, pid, graph.id, user, 'project.create')
    result = graph_payload(graph, (0, None, None))
    db.commit()
    return result


@router.patch('/{gid}')
def update_graph(pid: str, gid: str, data: GraphUpdate, db=Depends(session), user=Depends(current)):
    lock_registry(db, pid, user)
    graph = resolve_graph(db, pid, gid, edit=True)
    if graph.version != data.version:
        fail('Карточка графика изменилась. Обновите реестр', 409)
    seed_revision(db, pid, gid, user)
    before = dump(graph)
    if data.start_date != graph.start_date:
        graph.calculation_start = None
    for key, value in data.model_dump(exclude={'version'}).items():
        setattr(graph, key, value)
    graph.version += 1
    event(db, user, pid, 'Изменена карточка КСГ', graph, before)
    capture_revision(db, pid, gid, user, 'graph.edit')
    result = graph_payload(graph, graph_ranges(db, pid).get(gid, (0, None, None)))
    db.commit()
    return result


@router.patch('/{gid}/archive')
def archive_graph(pid: str, gid: str, data: GraphArchive, db=Depends(session), user=Depends(current)):
    lock_registry(db, pid, user)
    graph = resolve_graph(db, pid, gid)
    if is_frozen_graph(db, pid, gid):
        fail('Сначала открепите график от базового плана', 409)
    if (graph.archived_at is not None) != data.archived:
        if graph.version != data.version:
            fail('Карточка графика изменилась. Обновите реестр', 409)
        before = dump(graph)
        graph.archived_at = now() if data.archived else None
        graph.version += 1
        event(db, user, pid, 'КСГ перемещён в архив' if data.archived else 'КСГ восстановлен', graph, before)
    result = graph_payload(graph, graph_ranges(db, pid).get(gid, (0, None, None)))
    db.commit()
    return result


@router.post('/{source}/copy', status_code=201)
def copy_graph(pid: str, source: str, data: GraphCopy, db=Depends(session), user=Depends(current)):
    lock_registry(db, pid, user)
    source_id = None if source == 'primary' else resolve_graph(db, pid, source).id
    result = clone_graph(db, pid, user, source_id, data)
    capture_revision(db, pid, result['id'], user, 'project.create')
    db.commit()
    return result


def clone_graph(db, pid, user, source_id, data):
    graph = add_graph(db, pid, user, data)
    works = list(db.scalars(graph_works(pid, source_id).where(Work.archived.is_(False))))
    nodes = list(db.scalars(select(WbsNode).where(WbsNode.project_id == pid, WbsNode.graph_id == source_id,
                                                 WbsNode.archived_at.is_(None)).order_by(WbsNode.position, WbsNode.code)))
    mapping = copy_wbs_nodes(db, nodes, pid, graph.id)
    copy_works(db, works, pid, graph.id, mapping, include_fact=data.include_fact, keep_identity=True)
    event(db, user, pid, 'Создана копия КСГ', graph, reason='С фактом' if data.include_fact else 'Только план')
    dates = (min((work.start_date for work in works), default=None), max((work.end_date for work in works), default=None))
    return graph_payload(graph, (len(works), *dates))
