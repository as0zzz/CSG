"""Clone planning data while remapping physical work and WBS identifiers."""
from sqlalchemy import func, select

from .models import Dependency, Progress, ResourceAssignment, ResourceUsage, WbsNode, Work

PLANNED_FIELDS = ('code', 'title', 'section', 'contractor_id', 'responsible_id', 'axis_id',
                  'linear', 'start_m', 'end_m', 'location', 'start_date', 'end_date', 'unit', 'planned',
                  'calendar_id', 'planned_duration_days', 'constraint_type', 'constraint_date')


def available_code(code, reserved):
    candidate, number = code, 1
    while candidate in reserved:
        suffix = f'-{number}'
        candidate = code[:40 - len(suffix)] + suffix
        number += 1
    reserved.add(candidate)
    return candidate


def copy_wbs_nodes(db, nodes, pid, graph, *, parent=None):
    children = {}
    ids = {node.id for node in nodes}
    for node in nodes:
        children.setdefault(node.parent_id if node.parent_id in ids else None, []).append(node)
    peers = list(db.scalars(select(WbsNode).where(WbsNode.project_id == pid, WbsNode.graph_id == graph,
                                                  WbsNode.parent_id == parent)))
    reserved = {node.code for node in peers}
    position = max((node.position for node in peers), default=0)
    copies = {}
    pending = [(None, parent, reserved, position)]
    while pending:
        source_parent, target_parent, codes, index = pending.pop()
        for node in children.get(source_parent, []):
            index += 1
            row = WbsNode(project_id=pid, graph_id=graph, parent_id=target_parent, name=node.name,
                          code=available_code(node.code, codes), position=index)
            db.add(row)
            db.flush()
            copies[node.id] = row.id
            pending.append((node.id, row.id, set(), 0))
    return copies


def copy_works(db, works, pid, graph, wbs_mapping, *, include_fact=False, keep_identity=False):
    if not works:
        return
    ids = {work.id for work in works}
    accepted = dict(db.execute(select(Progress.work_id, func.sum(Progress.delta))
        .where(Progress.project_id == pid, Progress.work_id.in_(ids))
        .group_by(Progress.work_id)).all()) if include_fact and works[0].graph_id is None else {}
    reserved = set(db.scalars(select(Work.code).where(Work.project_id == pid, Work.graph_id == graph)))
    copies = {}
    for original in works:
        values = {key: getattr(original, key) for key in PLANNED_FIELDS}
        values['code'] = available_code(original.code, reserved)
        row = Work(project_id=pid, graph_id=graph, wbs_id=wbs_mapping.get(original.wbs_id), **values)
        if keep_identity:
            row.lineage_id = original.lineage_id or original.id
        if include_fact:
            row.actual_start, row.actual_end, row.status = original.actual_start, original.actual_end, original.status
            row.reference_actual = original.reference_actual if original.graph_id is not None else accepted.get(original.id, 0)
        db.add(row)
        copies[original.id] = row
    db.flush()
    for edge in db.scalars(select(Dependency).where(Dependency.project_id == pid,
                           Dependency.predecessor.in_(ids), Dependency.successor.in_(ids))):
        db.add(Dependency(project_id=pid, predecessor=copies[edge.predecessor].id, successor=copies[edge.successor].id,
                          kind=edge.kind, lag_days=edge.lag_days))
    copy_resource_assignments(db, copies, include_fact)


def copy_resource_assignments(db, works, include_fact):
    rows = list(db.scalars(select(ResourceAssignment).where(ResourceAssignment.work_id.in_(works),
                           ResourceAssignment.archived_at.is_(None))))
    replacements = {}
    for row in rows:
        assignment = ResourceAssignment(work_id=works[row.work_id].id, resource_id=row.resource_id, role_id=row.role_id,
                                        unit=row.unit, unit_rate=row.unit_rate, intensity=row.intensity,
                                        planned_qty=row.planned_qty, actual_qty=row.actual_qty if include_fact else 0,
                                        remaining_qty=row.remaining_qty if include_fact else row.planned_qty)
        db.add(assignment)
        replacements[row.id] = assignment
    if include_fact and replacements:
        db.flush()
        for usage in db.scalars(select(ResourceUsage).where(ResourceUsage.assignment_id.in_(replacements))):
            db.add(ResourceUsage(assignment_id=replacements[usage.assignment_id].id, author_id=usage.author_id,
                                 used_on=usage.used_on, delta=usage.delta, rate_at_entry=usage.rate_at_entry,
                                 created_at=usage.created_at))
