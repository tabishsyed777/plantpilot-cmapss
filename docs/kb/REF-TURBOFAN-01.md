---
doc_id: REF-TURBOFAN-01
title: Turbofan Stations and C-MAPSS Sensor Reference
source_type: public_reference
source: "General turbofan engineering; sensor list per Saxena et al. 2008, NASA C-MAPSS documentation"
tags: reference, sensors, turbofan, stations
---

# Turbofan Stations and C-MAPSS Sensor Reference

## Airflow path
A two-spool turbofan ingests air through the fan, splits it into bypass and core flow, compresses the core in the low- and high-pressure compressors (LPC, HPC), adds and burns fuel in the combustor, expands the gas through the high- and low-pressure turbines (HPT, LPT), and exhausts through the nozzle. Station numbering follows the usual convention: 2 is the fan inlet, 24 the LPC outlet, 30 the HPC outlet, 50 the LPT outlet.

## C-MAPSS measurements
The FD001..FD004 datasets provide three operational settings and 21 sensor channels, sampled once per operational cycle:

- s1 T2, total temperature at fan inlet
- s2 T24, total temperature at LPC outlet
- s3 T30, total temperature at HPC outlet
- s4 T50, total temperature at LPT outlet
- s5 P2, pressure at fan inlet
- s6 P15, total pressure in bypass duct
- s7 P30, total pressure at HPC outlet
- s8 Nf, physical fan speed
- s9 Nc, physical core speed
- s10 epr, engine pressure ratio
- s11 Ps30, static pressure at HPC outlet
- s12 phi, ratio of fuel flow to Ps30
- s13 NRf, corrected fan speed
- s14 NRc, corrected core speed
- s15 BPR, bypass ratio
- s16 farB, burner fuel-air ratio
- s17 htBleed, bleed enthalpy
- s18 Nf_dmd, demanded fan speed
- s19 PCNfR_dmd, demanded corrected fan speed
- s20 W31, HPT coolant bleed
- s21 W32, LPT coolant bleed

## Reading degradation
Every module leaves a fingerprint. Compressor fouling raises outlet temperature and lowers outlet pressure at a given speed. Turbine seal wear raises exhaust temperature and coolant flow. Fan bearing drag shows up in speed tracking and inlet conditions. Because the controller compensates to hold thrust, the raw values move less than the underlying efficiency loss; rolling means and ratios between sensors are more informative than single snapshots.

## Noise and operating conditions
C-MAPSS data are contaminated with sensor noise and start with different initial wear. FD001 has one operating condition and one fault mode (HPC degradation); FD002 has six conditions; FD003 adds fan degradation; FD004 has six conditions and two fault modes. Normalise by operating condition before comparing engines when using FD002/FD004.

## Reference
A. Saxena, K. Goebel, D. Simon, N. Eklund, "Damage Propagation Modeling for Aircraft Engine Run-to-Failure Simulation", PHM08, Denver, 2008.
