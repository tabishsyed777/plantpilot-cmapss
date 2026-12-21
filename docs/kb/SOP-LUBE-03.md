---
doc_id: SOP-LUBE-03
title: Lubrication System and Lube Pump Degradation
source_type: synthetic
source: "PlantPilot engineering - synthetic SOP, not an OEM document"
tags: lubrication, pump, oil, sop
---

# Lubrication System and Lube Pump Degradation

## Purpose and scope
Covers main lube pump wear, scavenge restrictions and oil pressure decay. Lubrication faults can destroy a bearing in minutes, so they always outrank a pure performance finding. Synthetic demo document only.

## Recognisable symptoms
A degrading lube pump shows falling supply pressure, rising oil temperature, and increasing metallic content. On the C-MAPSS sensor set the closest proxies are core speed (s9, s14) and the bleed-enthalpy family (s17), because the controller compensates speed while the accessory load changes. Treat a lube finding as corroborated only with an oil pressure or oil analysis indication; do not diagnose a pump from gas-path sensors alone.

## Inspection
1. Check oil pressure and temperature at idle and at high power against the maintenance manual limits.
2. Inspect the chip detector and cut open the filter element.
3. Pressure-check the pump and verify the scavenge lines are clear.
4. Confirm the oil tank level and sample for viscosity and water content.
5. If the pressure is low, do not continue running the engine - a bearing failure can follow within minutes.

## Disposition criteria
- Low oil pressure at idle: ground the engine and investigate before any further run.
- Metal on the chip detector: remove from service and inspect bearings.
- Slowly falling pressure with stable temperature and clean oil: schedule a pump replacement within 20 cycles.
- Sudden pressure loss: shut down, do not restart.

## Corrective action
Replace the lube pump (part LUBE_PUMP) and flush the system. Inspect the bearings for discolouration. Replace the oil filter and refill with the approved oil.

## Return to service
Run the engine at idle, verify pressure within limits, then a high-power check. Verify no leaks and stable pressure for five cycles.

## Safety notes
Hot oil can burn; allow the engine to cool. Dispose of contaminated oil according to local environmental rules.

## Records
Record pressures, oil analysis, pump serial number and the bearing inspection result.
