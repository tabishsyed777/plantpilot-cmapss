---
doc_id: REF-REGULATORY
title: Maintenance Programme and Airworthiness Reference (FAA / EASA)
source_type: public_reference
source: "Summary in own words of 14 CFR Part 121 subpart L, FAA AC 120-16 series, EASA Part-M and Part-145 (verify current text at faa.gov / easa.europa.eu)"
tags: regulatory, faa, easa, airworthiness, maintenance
---

# Maintenance Programme and Airworthiness Reference (FAA / EASA)

This note is a plain-language summary for the PlantPilot demo. It is not legal advice and does not reproduce the regulations; always consult the current published rule text and the operator's approved maintenance programme.

## Continuous airworthiness
An operator must maintain each aircraft and engine in an airworthy condition under an approved maintenance programme. In the United States the core requirement for air carriers sits in 14 CFR Part 121 subpart L (maintenance, preventive maintenance and alterations); in Europe, EASA Part-M covers continuing airworthiness management and Part-145 covers maintenance organisations. A maintenance action that affects airworthiness must be recorded and released by appropriately authorised staff.

## What a work order needs
A usable maintenance record identifies the engine or component, the finding, the reference procedure (OEM manual, service bulletin or approved SOP), the parts used, the person and organisation performing the work, and the release-to-service statement. Recommendations that lack a cited procedure are not actionable maintenance instructions; they are at most an inspection request.

## Approval and human oversight
Critical maintenance decisions require authorised human sign-off. An autonomous assistant may propose, rank and prepare a work order, but it must not release an engine to service. This is why PlantPilot routes every work order through a human approval gate and why the safety/policy agent blocks actions that are not on the allowed list or that lack a cited procedure.

## Deferral and MEL
Some defects may be deferred under the operator's Minimum Equipment List or a configuration deviation list, with defined limits and placards. A deferral is a documented decision by authorised staff - not a default when a part is unavailable. A critical engine finding (for example a hot-section crack or a bearing chip) is not deferrable.

## Records and traceability
Keep the sensor window, the diagnosis, the retrieval citations, the approval identity and the final work order together. Traceability is what lets an auditor reconstruct why an engine was pulled or kept flying.

## References
- 14 CFR Part 121, subpart L
- FAA AC 120-16 series (Air Carrier Maintenance Programs)
- EASA Part-M (Continuing Airworthiness) and Part-145 (Maintenance Organisations)
