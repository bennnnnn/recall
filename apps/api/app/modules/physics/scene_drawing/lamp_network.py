"""A bank of identical rated lamps on one battery. Reuse the native circuit layout."""

from app.modules.physics.display import plain_number
from app.modules.physics.extractors.circuits import stated_network
from app.modules.physics.extractors.counted_parts import counted_items
from app.modules.physics.givens import scan_givens
from app.modules.physics.numbers import normalize_physics_numbers
from app.modules.physics.scene_drawing.illustration import battery_circuit
from app.modules.physics.scene_drawing.values import plain_text
from app.modules.physics.schemas import CircuitNode, SimulationBlockSpec


def lamp_network(source: str, *, rewire: str | None = None) -> SimulationBlockSpec | None:
    """Rebuild a measured network from its validated parts. Only the wiring can change."""
    if len(source) > 1200:
        return None
    text = normalize_physics_numbers(plain_text(source))
    if not text:
        return None
    network = stated_network(text)
    groups = counted_items(text)
    if not network or len(groups) != 1 or groups[0].noun not in {"lamps", "bulbs"}:
        return None
    count = groups[0].count
    if not count or not 2 <= count <= 4:
        return None
    params = network.physics_params or {}
    r, v = params.get("R1"), params.get("V")
    if not r or not v or not (0 < r < 1e9 and 0 < v < 1e9):
        return None
    if len(params) != count + 1 or any(params.get(f"R{i + 1}") != r for i in range(count)):
        return None
    values = scan_givens(text)
    if len([g for g in values if g.unit]) != 2 or any(
        not g.unit and g.value != count for g in values
    ):
        return None
    mode = (network.physics_op or "").removesuffix("_current")
    if rewire:
        if mode == rewire:
            return None
        mode = rewire
    if mode not in ("series", "parallel"):
        return None
    label = f"{plain_number(r)} Ω"
    battery = f"{plain_number(v)} V"
    parts = [CircuitNode(part="bulb", label=label) for _ in range(count)]
    circuit = battery_circuit(parts, series=mode == "series", voltage=battery)
    return SimulationBlockSpec(
        type="circuit",
        circuit=circuit,
        title="Connected lamps",
        alt=f"A {battery} battery with {count} lamps of {label} each in {mode}.",
    )
