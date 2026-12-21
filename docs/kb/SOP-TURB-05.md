---
doc_id: SOP-TURB-05
title: HPT Seal Wear, Turbine Efficiency Loss and LPT Health
source_type: synthetic
source: "PlantPilot engineering - synthetic SOP, not an OEM document"
tags: turbine, hpt, lpt, seal, sop
---

# HPT Seal Wear, Turbine Efficiency Loss and LPT Health

## Purpose and scope
Covers high-pressure turbine (HPT) interstage seal wear, blade tip clearance growth and low-pressure turbine (LPT) efficiency loss. Synthetic demo document only.

## Recognisable symptoms
Seal wear lets hot gas bypass the turbine stage, so the turbine produces less work for the same pressure ratio. The exhaust temperature s4 (T50) rises, bleed enthalpy s17 moves, and the coolant flows s20 (W31, HPT) and s21 (W32, LPT) change as the seal gaps open. Bypass ratio s15 and LPT-side pressure s11 (Ps30) can shift as the operating point migrates. A combined s4 up, s17 up, s20/s21 up pattern points at the hot section rather than the compressor.

## Inspection
1. Borescope the HPT nozzle and blades for oxidation, cracks and tip rub.
2. Measure HPT and LPT blade tip clearances where ports allow.
3. Inspect the interstage seals for rubbing and material transfer.
4. Review the T50 trend normalised for ambient conditions.
5. Check the EGT margin against the OEM limit.

## Disposition criteria
- T50 trend positive but margin healthy: monitor, inspect at next planned opportunity.
- Seal wear with T50 margin below 15 degrees C: schedule replacement within 25 cycles.
- Cracked HPT blades or a visible tip-clearance exceedance: ground and overhaul.
- LPT efficiency loss confirmed: borescope LPT stages before deciding.

## Corrective action
Replace the HPT seal (part HPT_SEAL) or the affected turbine module. Inspect the mating rotor for rub damage. Do not blend HPT blades without engineering approval.

## Return to service
Verify T50 margin is restored, coolant flows are nominal, and no hot-section drift alerts remain for ten cycles.

## Safety notes
Turbine components are hot and heavy. Use the certified lifting equipment and follow the OEM torque values.

## Records
Record clearance measurements, T50 margin before/after, and the seal serial number.
