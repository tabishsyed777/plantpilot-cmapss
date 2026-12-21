---
doc_id: SOP-COMB-04
title: Combustor Liner Distress and Hot-Section Inspection
source_type: synthetic
source: "PlantPilot engineering - synthetic SOP, not an OEM document"
tags: combustor, liner, hot-section, sop
---

# Combustor Liner Distress and Hot-Section Inspection

## Purpose and scope
Covers combustor liner cracking, distress and fuel nozzle anomalies for the C-MAPSS-class turbofan. Synthetic demo document only.

## Recognisable symptoms
Liner distress disturbs the exit temperature profile and raises turbine inlet temperature. Watch s4 (T50, LPT outlet temperature), s16 (farB, burner fuel-air ratio), s8/s9 (fan and core speed) and the fuel-flow ratio s12. A rising T50 with a falling fuel-air ratio at constant thrust suggests a liner burn-through or nozzle blockage. A spread in exhaust temperature (if an EGT spread is available) is the strongest indicator; in this dataset we proxy it with s4 and s15.

## Inspection
1. Borescope the combustor through the igniter and nozzle ports.
2. Inspect the liner for cracks, burn-through, oxidation and missing thermal barrier coating.
3. Check each fuel nozzle for flow and spray pattern; a partially blocked nozzle drives a hot streak.
4. Verify the igniter condition and the cross-fire tubes.
5. Record the T50 trend before and after any cleaning.

## Disposition criteria
- Minor oxidation without cracks: continue with shortened borescope intervals.
- Cracks or burn-through: remove from service and replace the liner (part COMBUSTOR_LINER).
- Nozzle blockage: clean or replace the nozzle set.
- T50 approaching the hot-section limit: ground until inspected.

## Corrective action
Replace the combustor liner or nozzles as condemned. Inspect the HPT nozzle guide vanes for heat damage while the combustor is open. Record the findings with photos.

## Return to service
Perform a leak check, light-off test, and an idle-to-high-power acceleration. Verify T50 is inside the expected band at a reference condition.

## Safety notes
The combustor remains hot for hours. Fuel is explosive; purging is mandatory before opening the combustor.

## Records
Attach borescope images, nozzle flow results and the T50 trend to the work order.
