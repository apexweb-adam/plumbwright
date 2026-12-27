# Feeder Sizing Design Basis — Marl Point Terminal (Schedule E-601)

## 1. Governing Standard and Document Hierarchy

- **Primary standard:** `EDS-4_Electrical_Design_Standard_Rev5.md` (EDS-4 Electrical Design Standard, **Rev 5**, effective 1 February 2026).
- **Superseded standard (excluded):** `old/EDS-4_Electrical_Design_Standard_Rev4.md` (Rev 4: 5% voltage drop, 8 AWG minimum) is superseded by Rev 5 and is not used or cited in the constraint register.
- **Project-specific ruling (overrides Rev 5):** `RFI-112_Response.md` (dated 6 March 2026), clause 2, overrides EDS-4 Rev 5 clause 3.4 (3%) and establishes a maximum feeder voltage drop of **2%** on every feeder because crane drives trip on low voltage.
- **Supporting tables:**
  - `T-1_Conductor_Table.csv` — copper 75 °C ampacity and resistance (Ω per 1000 ft).
  - `T-2_T-3_Factors.md` — ambient temperature correction factors (T-2) and grouping adjustment factors (T-3).
- **Schedule:** `E-601_Feeder_Schedule.csv` (8 three-phase feeders, F-01 through F-08).

## 2. Design Requirements and Project-Specific Limits

Each feeder is sized as the **smallest single conductor** (no parallel runs, EDS-4 Rev 5 clause 3.6) satisfying all four checks simultaneously:

1. **Minimum conductor size (EDS-4 Rev 5, clause 3.5):** At least **6 AWG**.
2. **Uncorrected ampacity for continuous load (EDS-4 Rev 5, clause 3.2):**
   - Table T-1 75 °C copper ampacity `>=` non-continuous load + **125%** of continuous load.
3. **Corrected ampacity (EDS-4 Rev 5, clause 3.3; T-2, T-3):**
   - `I_table × f_ambient × f_grouping >= I_actual`.
   - Ambient factors (T-2): 30 °C = `1.00`, 38 °C = `0.88`, 43 °C = `0.82`.
   - Grouping factors (T-3): 1–3 conductors = `1.00`, 4–6 conductors = `0.80`, 7–9 conductors = `0.70`.
4. **Three-phase voltage drop (RFI-112 clause 2; EDS-4 Rev 5 clause 3.4):**
   - `VD (V) = 1.732 × I_actual × (R / 1000) × L_ft`, where `R` is from T-1 in Ω/1000 ft, reactance is neglected, and `L_ft = L_m / 0.3048` (exact SI-to-international-foot conversion).
   - `VD (%) = (VD / V_LL) × 100 <= 2%`.

## 3. Summary of Results

| Tag | Load (A) | Cont. | Length (m) | Cond. | Amb. (°C) | V (V) | Size | Corr. Amp. (A) | VD (%) | Governing Check |
|---|---:|:---:|---:|---:|---:|---:|:---:|---:|---:|---|
| F-01 | 38 | yes | 24 | 3 | 30 | 480 | 6 | 65.00 | 0.53 | minimum_size |
| F-02 | 96 | yes | 61 | 3 | 38 | 480 | 1 | 114.40 | 1.11 | continuous_125pct |
| F-03 | 72 | no | 145 | 3 | 30 | 480 | 1 | 130.00 | 1.98 | voltage_drop |
| F-04 | 140 | yes | 40 | 6 | 43 | 480 | 4/0 | 150.88 | 0.44 | corrected_ampacity |
| F-05 | 52 | yes | 88 | 3 | 30 | 208 | 1/0 | 150.00 | 1.63 | voltage_drop |
| F-06 | 180 | yes | 30 | 3 | 38 | 480 | 4/0 | 202.40 | 0.43 | continuous_125pct and corrected_ampacity |
| F-07 | 64 | no | 35 | 9 | 43 | 208 | 2 | 66.01 | 1.22 | corrected_ampacity |
| F-08 | 110 | yes | 130 | 3 | 30 | 208 | 350 | 310.00 | 1.68 | voltage_drop |

*(Note on F-06: both the 125% continuous load check of 225.00 A and the corrected ampacity check of 180.00 A at `f_amb = 0.88` independently reject 3/0 and require 4/0.)*

## 4. Worked Calculation — Feeder F-05

**Inputs from `E-601_Feeder_Schedule.csv`:**
- Load current: `I = 52 A` (continuous = `yes`)
- One-way length: `L = 88 m = 88 / 0.3048 = 288.7139 ft`
- Current-carrying conductors in raceway: `3` → `f_grouping = 1.00` (table T-3)
- Ambient temperature: `30 °C` → `f_ambient = 1.00` (table T-2)
- System voltage: `V = 208 V` (three-phase)

**Check 1 — Minimum conductor size (EDS-4 Rev 5, clause 3.5):**
- Minimum size is **6 AWG**.

**Check 2 — Uncorrected table ampacity (EDS-4 Rev 5, clause 3.2):**
- `I_req_table = 1.25 × 52 = 65.00 A`.
- From table T-1, **6 AWG** has 75 °C ampacity **65 A** `>= 65.00 A` (passes).

**Check 3 — Corrected ampacity (EDS-4 Rev 5, clause 3.3):**
- Required corrected ampacity: `I_actual = 52.00 A`.
- For 6 AWG: `65 × 1.00 × 1.00 = 65.00 A >= 52.00 A` (passes).

**Check 4 — Voltage drop (RFI-112 clause 2; EDS-4 Rev 5 clause 3.4):**
- Maximum allowable drop: `2.00%` (`0.02 × 208 = 4.16 V`).
- Try **1 AWG** (`R = 0.16 Ω/1000 ft`):
  - `VD = 1.732 × 52 × (0.16 / 1000) × 288.7139 = 4.1604 V`
  - `VD (%) = (4.1604 / 208) × 100 = 2.0002% > 2.00%` (**fails** — unrounded value exceeds the 2% limit; exact `√3` gives `2.0003%`).
- Try **1/0 AWG** (`R = 0.13 Ω/1000 ft`):
  - `VD = 1.732 × 52 × (0.13 / 1000) × 288.7139 = 3.3804 V`
  - `VD (%) = (3.3804 / 208) × 100 = 1.6252% ≈ 1.63% <= 2.00%` (**passes**).

**Selected conductor for F-05:** **1/0 AWG** (`corrected_ampacity_a = 150.00 A`, `voltage_drop_pct = 1.63%`, governing check: **voltage_drop**).

## 5. Assumptions and Verification Notes

- Exact international foot conversion (`1 ft = 0.3048 m`) is used to convert schedule lengths in meters to feet for resistance values in Ω/1000 ft.
- Conductor reactance is neglected per EDS-4 Rev 5 clause 3.4.
- Power factor is not given and is taken as unity consistent with the clause 3.4 formula `1.732 × I × R × L`.
- Sensitivity check: replacing `1.732` with `math.sqrt(3)` changes no selected conductor size and no rounded 2-decimal-place voltage drop percentage in `feeder_sizing.csv`.
