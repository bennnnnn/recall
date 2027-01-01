"""Model identifies the physical setup. The server owns every plotted point."""

SCHEMATIC_CONTRACT = """
For the systems below use this block in preference to other kinds (including wave or circuit).
{"kind":"schematic","system":"...","data":{"role":"exact quantity copied from question with unit"}}
Copy stated inputs only. No derived quantities, coordinates, defaults or answers.
Use exactly these systems and role names. Omit optional fields when absent.
* pipe: steady incompressible flow. inlet_radius, outlet_radius, inlet_speed. Each
  radius may instead be inlet_diameter, outlet_diameter, inlet_area or outlet_area
  as stated. If the known speed is downstream use outlet_speed instead.
* double_slit: bright fringe spacing. Empty data (server reads all three lengths).
* doppler: moving sound source, stationary listener. Empty data (server reads the motion).
* transformer: ideal, primary_turns, secondary_turns (numbers only), optional
  primary_voltage, secondary_voltage, primary_current, secondary_current.
* spectrum: electromagnetic bands by wavelength and frequency. Empty data.
* parallax: stellar annual parallax. Supply ONE exact input with angular unit:
  angle for annual parallax p (one AU), full_shift for the total apparent motion
  between opposite orbital positions (2p). Other or unclear baselines are unsupported.
* hydrogen: a single transition. Empty data (server reads both energy levels).
* diode: forward biased diode with a single series resistor on DC. supply,
  drop, resistance. For a reversal comparison give the original forward setup.
If no supported setup matches use another appropriate block or null.
"""
