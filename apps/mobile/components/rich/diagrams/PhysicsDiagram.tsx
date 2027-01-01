/**
 * LazyHeavyRich routes the simulation kinds listed in diagramKind here.
 * The server computes the physical geometry and motion samples.
 */
import { useMemo } from "react";

import { CircuitDiagram } from "@/components/rich/diagrams/CircuitDiagram";
import { DiagramFallback } from "@/components/rich/diagrams/DiagramFrame";
import { FieldDiagram } from "@/components/rich/diagrams/FieldDiagram";
import { RayDiagram } from "@/components/rich/diagrams/RayDiagram";
import { parsePhysicsDiagram } from "@/components/rich/diagrams/spec";
import { SchematicDiagram } from "@/components/rich/diagrams/SchematicDiagram";
import { WaveDiagram } from "@/components/rich/diagrams/WaveDiagram";
import { useFenceRefused } from "@/components/rich/useFenceRefused";
import { type DiagramKind } from "@/lib/physics/diagramKind";

export function PhysicsDiagram({ content, kind }: { content: string; kind: DiagramKind }) {
  const spec = useMemo(() => parsePhysicsDiagram(content, kind), [content, kind]);
  // Its kind was read to route it here: what failed is the rest of the body.
  useFenceRefused("simulation", content, spec === null, undefined, "invalid_spec");
  if (!spec) return <DiagramFallback />;
  switch (spec.kind) {
    case "circuit":
      return <CircuitDiagram spec={spec} />;
    case "rays":
      return <RayDiagram spec={spec} />;
    case "wave":
      return <WaveDiagram spec={spec} content={content} />;
    case "schematic":
      return <SchematicDiagram spec={spec} content={content} />;
    case "field":
      return <FieldDiagram spec={spec} />;
  }
}
