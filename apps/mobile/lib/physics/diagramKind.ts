/**
 * Scenes with no moving bodies: the server sends the network, the optical
 * layout, the wave frames, traced field lines or sampled schematic, and `components/rich/diagrams/` lays them out.
 * Everything else in a `simulation` fence is `SimulationBlock`'s.
 */
import { isJsonRecord, readJson } from "@/lib/fence/json";

export const DIAGRAM_KINDS = ["circuit", "rays", "wave", "field", "schematic"] as const;
export type DiagramKind = (typeof DIAGRAM_KINDS)[number];

/** The diagram kind a fence's JSON names, or null for a body scene or bad JSON. */
export function diagramKind(raw: string): DiagramKind | null {
  const data = readJson(raw.trim())?.value;
  const type = isJsonRecord(data) ? data.type : undefined;
  return DIAGRAM_KINDS.includes(type as DiagramKind) ? (type as DiagramKind) : null;
}
