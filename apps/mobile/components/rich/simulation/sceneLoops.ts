import { type SceneLayout, type SimulationSpec } from "@/lib/physics/simulation";
import { isClosedPath } from "@/lib/physics/simulation/paths";

const PERIODIC: readonly SimulationSpec["type"][] = ["orbit", "spring", "pendulum"];

/** Periodic motion goes round again while playing; the rest hold their end. An orbit that
 * does not close (a wheel speeding up for 4 s) holds its end too. */
export function sceneLoops(spec: SimulationSpec, layout: Pick<SceneLayout, "tracks">): boolean {
  return PERIODIC.includes(spec.type) && (spec.type !== "orbit" || layout.tracks.some(isClosedPath));
}
