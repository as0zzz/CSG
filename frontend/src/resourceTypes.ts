export type ResourceKind = "labor" | "equipment" | "material" | "quantity" | "cost";

export const RESOURCE_KINDS: Record<ResourceKind, string> = {
  labor: "Трудовой", equipment: "Нетрудовой / техника", material: "Материал",
  quantity: "Физический объём", cost: "Стоимость",
};

export type ResourceRole = {
  id: string; code: string; name: string; parent_id: string | null; calendar_id: string | null;
  rate: number | null; intensity: number | null; version: number;
};

export type ProjectResource = ResourceRole & {
  kind: ResourceKind; unit: string; role_id: string | null; capacity: number | null;
};

export type ResourceCatalog = { resources: ProjectResource[]; roles: ResourceRole[] };

export type ResourceAssignment = {
  id: string; version: number; work_id: string; name: string; code: string; kind: ResourceKind | "role";
  resource_id: string | null; role_id: string | null; resource_calendar_id: string | null;
  capacity: number | null; unit: string; intensity: number; unit_rate: number | null;
  planned_qty: number; actual_qty: number; remaining_qty: number; forecast_qty: number; has_usage: boolean;
};
