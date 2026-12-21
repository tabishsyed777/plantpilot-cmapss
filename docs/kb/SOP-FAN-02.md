---
doc_id: SOP-FAN-02
title: Fan Bearing Wear Inspection and Replacement
source_type: synthetic
source: "PlantPilot engineering - synthetic SOP, not an OEM document"
tags: fan, bearing, vibration, sop
---

# Fan Bearing Wear Inspection and Replacement

## Purpose and scope
This procedure addresses fan and low-pressure spool bearing wear on the C-MAPSS-class turbofan. Fan bearing distress changes fan speed relationships, inlet temperatures and pressures, and ultimately threatens containment. Synthetic demo document only.

## Recognisable symptoms
Bearing wear increases drag and rub, so the fan may need more power for the same speed. Watch s1 (T2, fan inlet temperature), s5 (P2, fan inlet pressure), s8 (Nf), s10 (epr), s13 (NRf) and s18/s19 (demanded fan speed). A fan-side fault typically shows fan speed and pressure-ratio deviations earlier than core temperatures. Rising fan inlet temperature with falling pressure ratio at constant demanded speed is a classic fan bearing pattern. Metallic debris in the oil and a rising oil temperature corroborate the finding.

## Inspection
1. Review the vibration trend if available; look for the bearing defect frequencies (see REF-BEARING-FAULTS).
2. Sample the oil for chip content and spectrometric metal analysis.
3. Check fan rotation drag by hand only after the engine is safe and the starter is isolated.
4. Inspect the inlet for visible rubbing, and check the fan case for transfer.
5. Compare s8 and s18: a persistent gap between demanded and achieved fan speed suggests increased bearing drag.

## Disposition criteria
- Isolated single-sensor spike: no action beyond monitoring.
- Persistent fan-side drift with RUL above 40 cycles: schedule an oil analysis and borescope at the next opportunity.
- RUL below 20 cycles, magnetic chip detector activation, or abnormal vibration: ground the engine and replace the fan bearing (part FAN_BEARING).
- Any audible growl or visible heat discolouration: immediate removal from service.

## Corrective action
Replace the fan bearing assembly. Inspect the shaft journal for fretting and measure runout. Balance the fan after reassembly. Do not reuse a bearing with any visible spalling, even if it turns freely.

## Return to service
Verify smooth rotation, acceptable oil consumption, and stable fan speed tracking for ten cycles. Fan vibration must be below the alert threshold.

## Safety notes
Fan blades can store energy; never rotate the assembly with the starter connected. Use the correct bearing puller - heat and force on the shaft can ruin the journal.

## Records
Record bearing part number, serial number, oil analysis result and post-installation vibration.
