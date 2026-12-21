---
doc_id: REF-BEARING-FAULTS
title: Rolling-Element Bearing Fault Signatures
source_type: public_reference
source: "General machinery-diagnostics reference (vibration analysis practice)"
tags: bearing, vibration, reference, fault-signature
---

# Rolling-Element Bearing Fault Signatures

## Why bearings matter
Rolling-element bearings support the fan and both spools. A failed bearing can seize a rotor or destroy a shaft, so bearing indications always outrank performance-only findings. Lubrication starvation can destroy a bearing in minutes; wear from contamination, misalignment or fatigue develops over hundreds of hours.

## Characteristic defect frequencies
For a bearing with ``n`` balls of diameter ``d`` on a pitch diameter ``D`` at contact angle zero and shaft speed ``fr``:

- Ball pass frequency, outer race (BPFO) = (n fr / 2) (1 - d/D cos a)
- Ball pass frequency, inner race (BPFI) = (n fr / 2) (1 + d/D cos a)
- Ball spin frequency (BSF) = (D fr / 2d) (1 - (d/D cos a)^2)
- Fundamental train frequency (FTF) = (fr / 2) (1 - d/D cos a)

A damaged outer race excites BPFO with harmonics; an inner race excites BPFI modulated by shaft speed; a rolling element excites BSF with a cage-rate sideband. Bearing frequencies are non-integer multiples of shaft speed, which helps separate them from imbalance (1x) and misalignment (2x).

## Wear stages
1. Lubricant film degradation: rising temperature, ultrasonic energy, no classic vibration peaks yet.
2. Incipient spalling: defect frequencies appear with sidebands; oil debris increases.
3. Advanced wear: harmonics and broadband noise rise; a "growl" may be audible.
4. Failure: cage damage, sudden vibration increase, possible seizure.

## Corroborating evidence
Oil analysis (spectrometric metals, chip detector), temperature trend, and fan-speed tracking error. A single vibration peak is not proof; require persistence and corroboration.

## Handling
Do not reuse a bearing that shows spalling even if it rotates freely. Follow the OEM removal and installation procedure, protect the journal, and balance the rotor afterwards.
