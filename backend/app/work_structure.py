"""Editable work breakdown structure scoped to one project and graph."""
from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select

from .db import session
from .models import WbsNode, Work, now
from .revision_store import capture_revision, seed_revision
from .schedule_copy import copy_wbs_nodes, copy_works
from .schedule_registry import graph_works, lock_registry, resolve_graph
from .schemas import Input
from .security import contractor_only, current, membership
from .services import dump, event, fail

router = APIRouter(prefix='/api/projects/{pid}/wbs', tags=['Структура работ'])
CODE_PATTERN = r'^[A-Za-zА-Яа-яЁё0-9_\-]+$'


class NodeInput(Input):
    name: str = Field(min_length=1, max_length=200)
    parent_id: str | None = Field(default=None, min_length=1, max_length=36)
    code: str | None = Field(default=None, min_length=1, max_length=40, pattern=CODE_PATTERN)
    count: int = Field(default=1, ge=1, le=50)


class NodeEdit(Input):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=40, pattern=CODE_PATTERN)
    version: int = Field(ge=1)


class NodeMove(Input):
    version: int = Field(ge=1)
    parent_id: str | None = Field(default=None, min_length=1, max_length=36)
    before_id: str | None = Field(default=None, min_length=1, max_length=36)


class NodeArchive(Input):
    version: int = Field(ge=1)
    archived: bool


class NodeCopy(Input):
    target_graph: str | None = Field(default=None, min_length=1, max_length=36)
    parent_id: str | None = Field(default=None, min_length=1, max_length=36)


def nodes_in_graph(db, pid, graph):
    return list(db.scalars(select(WbsNode).where(WbsNode.project_id == pid, WbsNode.graph_id == graph)
                           .order_by(WbsNode.position, WbsNode.code, WbsNode.id)))


def structure_payload(db, pid, graph, member):
    nodes = nodes_in_graph(db, pid, graph)
    if not contractor_only(member):
        return [dump(node) for node in nodes]
    by_id = {node.id: node for node in nodes if node.archived_at is None}
    assigned = db.scalars(select(Work.wbs_id).where(Work.project_id == pid, Work.graph_id == graph,
        Work.archived.is_(False), Work.contractor_id == member.contractor_id, Work.wbs_id.is_not(None)).distinct())
    allowed = set()
    for node_id in assigned:
        while node_id in by_id and node_id not in allowed:
            allowed.add(node_id)
            node_id = by_id[node_id].parent_id
    return [dump(node) for node in nodes if node.id in allowed]


def resolve_wbs(db, pid, graph, node_id):
    if node_id is None:
        return
    node = db.scalar(select(WbsNode).where(WbsNode.id == node_id, WbsNode.project_id == pid,
                                          WbsNode.graph_id == graph, WbsNode.archived_at.is_(None)))
    if node is None:
        fail('Элемент ИСР недоступен в этом графике', 422)


def find_node(nodes, node_id, *, active=True):
    node = next((item for item in nodes if item.id == node_id), None)
    if node is None or (active and node.archived_at is not None):
        fail('Элемент ИСР не найден в этом графике', 404)
    return node


def branch_nodes(nodes, root):
    children = {}
    for node in nodes:
        children.setdefault(node.parent_id, []).append(node)
    result, pending = [], [root]
    while pending:
        node = pending.pop()
        result.append(node)
        pending.extend(reversed(children.get(node.id, ())))
    return result


def check_version(node, version):
    if node.version != version:
        fail('Элемент ИСР изменился. Обновите структуру', 409)


def same_level(nodes, parent_id, exclude=None):
    return [node for node in nodes if node.parent_id == parent_id and node.id != exclude]


def check_code(peers, code):
    if any(node.code == code for node in peers):
        fail('Этот код уже существует на выбранном уровне ИСР', 409)


def edit_scope(db, pid, graph, user):
    lock_registry(db, pid, user)
    selected = resolve_graph(db, pid, graph, edit=True)
    seed_revision(db, pid, graph, user)
    return selected, nodes_in_graph(db, pid, graph)


def finish(db, pid, graph, user, response):
    if graph is not None:
        graph.updated_at = now()
    capture_revision(db, pid, graph.id if graph is not None else None, user, 'wbs.change')
    db.commit()
    return response


@router.get('')
def list_nodes(pid: str, db=Depends(session), user=Depends(current), graph: str | None = None):
    member = membership(db, user, pid)
    resolve_graph(db, pid, graph)
    return structure_payload(db, pid, graph, member)


@router.post('', status_code=201)
def create_nodes(pid: str, data: NodeInput, db=Depends(session), user=Depends(current), graph: str | None = None):
    selected, nodes = edit_scope(db, pid, graph, user)
    if data.parent_id:
        find_node(nodes, data.parent_id)
    peers = same_level(nodes, data.parent_id)
    if data.code is not None:
        if data.count != 1:
            fail('Укажите код только при создании одного элемента')
        check_code(peers, data.code)
    reserved = {node.code for node in peers}
    next_code = max((int(code) for code in reserved if code.isdecimal() and len(code) < 40), default=0) + 1
    last_position = max((node.position for node in peers), default=0)
    created = []
    for offset in range(1, data.count + 1):
        while f'{next_code:02d}' in reserved:
            next_code += 1
        code = data.code or f'{next_code:02d}'
        next_code += 1
        name = data.name if data.count == 1 else f'{data.name[:196]} {offset}'
        node = WbsNode(project_id=pid, graph_id=graph, parent_id=data.parent_id, code=code,
                       name=name, position=last_position + offset)
        db.add(node)
        event(db, user, pid, 'Создан элемент ИСР', node)
        created.append(dump(node))
    return finish(db, pid, selected, user, created)


@router.patch('/{nid}')
def update_node(pid: str, nid: str, data: NodeEdit, db=Depends(session), user=Depends(current), graph: str | None = None):
    selected, nodes = edit_scope(db, pid, graph, user)
    node = find_node(nodes, nid)
    check_version(node, data.version)
    check_code(same_level(nodes, node.parent_id, nid), data.code)
    before = dump(node)
    node.name, node.code, node.version = data.name, data.code, node.version + 1
    event(db, user, pid, 'Изменён элемент ИСР', node, before)
    return finish(db, pid, selected, user, dump(node))


@router.patch('/{nid}/move')
def move_node(pid: str, nid: str, data: NodeMove, db=Depends(session), user=Depends(current), graph: str | None = None):
    selected, nodes = edit_scope(db, pid, graph, user)
    node = find_node(nodes, nid)
    check_version(node, data.version)
    if data.parent_id is not None:
        find_node(nodes, data.parent_id)
        if data.parent_id in {item.id for item in branch_nodes(nodes, node)}:
            fail('Нельзя перенести ветвь в саму себя или в её дочерний элемент', 409)
    peers = same_level(nodes, data.parent_id, nid)
    check_code(peers, node.code)
    ordered = [item for item in peers if item.archived_at is None]
    index = next((i for i, peer in enumerate(ordered) if peer.id == data.before_id), len(ordered))
    if index == len(ordered) and data.before_id is not None:
        fail('Позиция не найдена на целевом уровне ИСР', 409)
    before = dump(node)
    ordered.insert(index, node)
    node.parent_id, node.version = data.parent_id, node.version + 1
    for position, item in enumerate(ordered, start=1):
        if item.position != position and item.id != nid:
            item.version += 1
        item.position = position
    event(db, user, pid, 'Перемещён элемент ИСР', node, before)
    return finish(db, pid, selected, user, dump(node))


@router.patch('/{nid}/archive')
def archive_node(pid: str, nid: str, data: NodeArchive, db=Depends(session), user=Depends(current), graph: str | None = None):
    selected, nodes = edit_scope(db, pid, graph, user)
    node = find_node(nodes, nid, active=False)
    if (node.archived_at is not None) == data.archived:
        return dump(node)
    check_version(node, data.version)
    if not data.archived and node.parent_id is not None:
        find_node(nodes, node.parent_id)
    before = dump(node)
    stamp = node.archived_at
    new_stamp = now() if data.archived else None
    for item in branch_nodes(nodes, node):
        if item.archived_at == stamp:
            item.archived_at, item.version = new_stamp, item.version + 1
    event(db, user, pid, 'Ветвь ИСР перемещена в архив' if data.archived else 'Ветвь ИСР восстановлена', node, before)
    return finish(db, pid, selected, user, dump(node))


@router.post('/{nid}/copy', status_code=201)
def copy_node(pid: str, nid: str, data: NodeCopy, db=Depends(session), user=Depends(current), graph: str | None = None):
    lock_registry(db, pid, user)
    resolve_graph(db, pid, graph)
    target = resolve_graph(db, pid, data.target_graph, edit=True)
    seed_revision(db, pid, data.target_graph, user)
    if data.parent_id is not None:
        resolve_wbs(db, pid, data.target_graph, data.parent_id)
    nodes = nodes_in_graph(db, pid, graph)
    root = find_node(nodes, nid)
    subtree = [node for node in branch_nodes(nodes, root) if node.archived_at is None]
    mapping = copy_wbs_nodes(db, subtree, pid, data.target_graph, parent=data.parent_id)
    works = list(db.scalars(graph_works(pid, graph).where(Work.wbs_id.in_(mapping), Work.archived.is_(False))))
    copy_works(db, works, pid, data.target_graph, mapping)
    copied = db.get(WbsNode, mapping[nid])
    event(db, user, pid, 'Скопирована ветвь ИСР', copied)
    return finish(db, pid, target, user, dump(copied))
