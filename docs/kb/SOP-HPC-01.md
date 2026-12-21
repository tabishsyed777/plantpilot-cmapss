---
doc_id: SOP-HPC-01
title: HPC Blade Fouling, Erosion and Clearance Degradation
source_type: synthetic
source: "PlantPilot engineering - synthetic SOP, not an OEM document"
tags: hpc, compressor, blade, borescope, sop
---

# HPC Blade Fouling, Erosion and Clearance Degradation

## Purpose and scope
This standard operating procedure covers high-pressure compressor (HPC) blade fouling, erosion, tip-clearance growth and seal wear on the C-MAPSS-class turbofan. It applies when HPC efficiency is suspected from trending data, a drift alert, or a borescope finding. It is a synthetic procedure written for the PlantPilot demo and must be replaced by the OEM maintenance manual before use on a real engine.

## Recognisable symptoms
HPC degradation reduces compressor efficiency and flow capacity. The classic signature is a rising HPC outlet temperature (s3, T30) together with a falling HPC outlet pressure (s7, P30; s11, Ps30) for the same corrected speed (s9, s14). Fuel flow per unit of pressure (s12, phi) tends to rise as the controller fights to hold thrust, and bleed flows (s20, W31; s21, W32) can move as clearances open. Core speed may drift upward to maintain demanded fan speed (s8, s13, s18, s19).

Key indicators to rank first: s3, s7, s11, s12, s20, s21. A simultaneous rise in s3 and fall in s7/s11 with s12 rising is the strongest HPC pattern in this dataset.

## Inspection
1. Confirm the trend persists for at least six consecutive cycles after the rolling z-score exceeds three sigma on two or more sensors. Single-cycle spikes are usually sensor noise.
2. Perform a borescope inspection of the HPC stages, looking for leading-edge erosion, tip rubbing, and seal material transfer.
3. Compare the compressor map point against the nominal map: record corrected flow, pressure ratio and efficiency at the current speed.
4. Check the bleed valve state. A stuck-open bleed valve can mimic HPC efficiency loss and must be excluded before condemning blades.
5. Record blade tip clearance if the inspection port allows.

## Disposition criteria
- Drift on fewer than two HPC sensors and stable RUL: continue operation, increase trend monitoring.
- Predicted RUL below 40 cycles or a persistent multi-sensor HPC pattern: open an inspection work order.
- Predicted RUL below 15 cycles, visible blade damage, or a hard pressure-ratio limit exceedance: ground the engine and replace the HPC blade set.
- Metal transfer on seals or visible cracks: mandatory removal from service; no dispatch.

## Corrective action
Replace the HPC blade set (part HPC_BLADE_SET) when condemned. Inspect and clean the mating drum and seals. Retain removed blades for laboratory analysis and record serial numbers. If the part is unavailable, escalate to engineering and park the engine rather than deferring a critical finding.

## Return to service
Run a full-speed functional check, verify s3, s7 and s11 return inside the historical band, and confirm fuel flow at a reference speed is within 2 percent of the baseline engine. A successful check requires no active drift alert for ten cycles.

## Safety notes
Never turn the compressor by hand while the starter is pressurised. Wear eye protection during borescope work. HPC components are life-limited; never mix blades from different part numbers or life buckets.

## Records
Attach the sensor window, the borescope images, the disposition (continue / inspect / replace / ground) and the approving inspector to the work order.
