![Billigste Varmekilde logo](assets/logo.png)

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?style=for-the-badge)](https://hacs.xyz/)
[![CI](https://img.shields.io/github/actions/workflow/status/MRDonnii/billigste_varmekilde/ci.yml?branch=main&style=for-the-badge&label=CI)](https://github.com/MRDonnii/billigste_varmekilde/actions/workflows/ci.yml)
[![GitHub Release](https://img.shields.io/github/v/release/MRDonnii/billigste_varmekilde?include_prereleases&style=for-the-badge)](https://github.com/MRDonnii/billigste_varmekilde/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-Integration-18BCF2.svg?style=for-the-badge&logo=home-assistant&logoColor=white)](https://www.home-assistant.io/)

# Billigste Varmekilde

**Billigste Varmekilde** er en Home Assistant-integration (HACS), der time for time beregner den reelle pris pr. leveret kWh varme (`kr/kWh varme`) for din primære varmekilde (fjernvarme, gas eller olie) sammenlignet med din varmepumpe korrigeret for udetemperatur og aktuel elpris.

---

## Hvad gør den & hvad bruges den til?

Når elprisen svinger fra 0,50 kr til 4,50 kr/kWh i løbet af døgnet — og varmepumpens virkningsgrad (COP) samtidig ændrer sig med udetemperaturen — er det umuligt at gætte i hovedet, hvad der er billigst lige nu.

- **Reelle tal i stedet for mavefornemmelse:** Indregner både spotpris/tariffer, fast pris på fjernvarme/gas/olie samt varmepumpens faktiske COP-kurve ved aktuel udetemperatur.
- **Rådgivning eller fuld automatik:** Brug den som ren anbefaling på dit dashboard, eller lad den skifte varmepumpen til/fra automatisk med indbygget hysterese og minimum-køretid, så kompressoren skånes.
- **Direkte synlig besparelse:** Se præcis hvornår det betaler sig at skifte, og undgå at varme dyrt i kogespidsen.
- **Hvem er den til?** Boligejere med både luft-til-luft/luft-til-vand varmepumpe og fjernvarme, gas- eller oliefyr.

## Tilhørende dashboard-kort

Integrationen har sit eget skræddersyede Lovelace-kort i kortpakken **[MRDonnii/ha-smart-home-cards](https://github.com/MRDonnii/ha-smart-home-cards)** (installeres nemt via HACS):

- **Dedikeret kort:** `custom:ha-heat-economy-card` — viser live-status, nøgletal og hurtige betjeningsknapper i et gennemført, mobilvenligt design.
- **Samlet hus-overblik (`custom:ha-hus-helbred-card`):** Indgår også som en del af det samlede sundheds- og driftsoverblik i `ha-smart-home-cards`, så du kan se husets tilstand på ét kort.

---

## Funktioner

- **Reel varmepris (kr/kWh varme):** Sammenligner aktuel elpris (inkl. tariffer og moms) divideret med varmepumpens aktuelle COP mod din primære varmekilde (live prissensor eller fast fallback-pris).
- **4-punkts udetemperatur-afhængig COP-kurve:** Lineær interpolation mellem `−7 °C`, `+2 °C`, `+7 °C` og `+12 °C` (ekstrapoleres ned til gulv på `1,5` under `−7 °C`, holdes flad over `+12 °C`).
- **Hysterese mod unødig skiften:** Kombinerer justerbar **pris-margin (%)** og **tidshysterese** (forsinkelse før tænding og slukning).
- **Billigste forvarmningsvindue:** Hvis din elpris-sensor leverer time- eller kvarterspriser (f.eks. Strømligning, Nord Pool eller Energi Data Service), finder integrationen det billigste sammenhængende forvarmningsvindue og vurderer, om forvarmning er lønsom efter varmetabsmargin.
- **Valgfri automatisk styring med sikkerhedsgrænser:**
  - Tænder kun varmepumper, der står slukket, og slukker kun enheder, integrationen selv har tændt.
  - Rører aldrig rumtermostater eller radiatorer.
  - Respekterer åbne døre/vinduer, ferietilstand og maks. måltemperatur.
  - Sætter automatisk en enhed på pause (standard 3 timer), hvis den ændres manuelt eller slukkes udefra.
- **Fjernvarme-effektivitet & rapportstatus (valgfri):**
  - Beregner live afkøling `ΔT = fremløb − retur` samt energivægtet afkøling `kWh / (m³ × 1,163)`.
  - Dags- og månedsopsummering med forbrug, graddage, rumvarme pr. graddag og sammenligning med forrige måned (via `recorder`-statistik).
- **Fuld opsætning i brugerfladen:** Config Flow + Options Flow på dansk og engelsk — ingen YAML påkrævet.

---

## Installation via HACS

1. Åbn **HACS** i Home Assistant.
2. Vælg menuen (⋮) øverst til højre → **Tilpassede arkiver (Custom repositories)**.
3. Tilføj arkivets URL: `https://github.com/MRDonnii/billigste_varmekilde` med kategori **Integration**.
4. Søg efter **Billigste Varmekilde** i HACS og tryk **Download**.
5. Genstart Home Assistant.
6. Gå til **Indstillinger → Enheder og tjenester → Tilføj integration** og søg efter **Billigste Varmekilde**.

### Manuel installation

Kopiér mappen `custom_components/billigste_varmekilde` til din Home Assistant-konfigurationsmappe under `config/custom_components/billigste_varmekilde`, og genstart Home Assistant.

---

## Sådan virker COP-kurven

En varmepumpes virkningsgrad (**COP** — *Coefficient of Performance*) falder, når det bliver koldere udenfor. Ved f.eks. `+7 °C` kan en varmepumpe typisk levere `3,7 kWh` varme pr. `1 kWh` strøm, mens den ved `−7 °C` måske leverer `2,6 kWh`.

Integrationen beregner:

```text
Varmepumpe varmepris (kr/kWh) = Aktuel elpris (kr/kWh) / COP(udetemperatur)
Break-even elpris (kr/kWh)    = Primær varmepris (kr/kWh) × COP(udetemperatur)
```

Hvis din fjernvarme f.eks. koster `0,60 kr/kWh` og din aktuelle COP er `3,5`, er varmepumpen billigere, så snart elprisen er under `2,10 kr/kWh` (og med 10 % pris-margin under `1,89 kr/kWh`).

Standard-COP-kurven (`2,6 / 3,0 / 3,7 / 4,4`) er et konservativt udgangspunkt inkl. afrimning og kan finjusteres i **Indstillinger → Konfigurer → COP-kurve og hysterese**.

---

## Opsætning i UI

Opsætningen er delt i fire overskuelige trin, som alle kan ændres senere i Options Flow:

1. **Varmekilder og sensorer:** Vælg primær varmekilde (fjernvarme, gas, olie, andet), fast/reserve varmepris, valgfri live prissensor, elpris-sensor (+ valgfri i-morgen-sensor) samt udetemperatur-sensor (+ valgfri reserve).
2. **COP-kurve og hysterese:** Indstil de fire COP-punkter, pris-margin (%), tænd-/sluk-forsinkelse, varmetab (W/K), varmepumpe-kapacitet (kW) og forvarmningsvindue.
3. **Styring og sikkerhedsgrænser:** Vælg **Kun anbefaling** eller **Automatisk styring**, vælg varmepumper (`climate`), evt. tilknyttede rumtermostater, dør-/vinduessensorer, ferietilstand, forspring og pause-varighed.
4. **Fjernvarme-effektivitet (valgfri):** Tilknyt fremløbs- og returtemperatur, energi- og volumenmåler samt ønsket minimum afkøling (`ΔT`, standard `25 K`).

---

## Entiteter

### Sensorer
| Entity ID | Beskrivelse | Enhed |
|---|---|---|
| `sensor.billigste_varmekilde` | Billigste varmekilde lige nu (`varmepumpe`, `fjernvarme`, `gas`, `olie`, `andet`, `ukendt`) + break-even og styringsinfo | — |
| `sensor.billigste_varmekilde_varmepumpe_pris` | Reel varmepris for varmepumpe | `kr/kWh` |
| `sensor.billigste_varmekilde_fjernvarme_pris` | Reel varmepris for primær varmekilde | `kr/kWh` |
| `sensor.billigste_varmekilde_aktuel_cop` | Beregnet COP ved aktuel udetemperatur | — |
| `sensor.billigste_varmekilde_besparelse_procent` | Besparelse ved varmepumpe ift. primær kilde (positiv = varmepumpe billigst) | `%` |
| `sensor.billigste_varmekilde_besparelse_kr_kwh` | Prisforskel pr. kWh varme (`primær − varmepumpe`) | `kr/kWh` |
| `sensor.billigste_varmekilde_besparelse_pr_time` | Estimeret besparelse pr. time ved aktuelt varmebehov | `kr/h` |
| `sensor.billigste_varmekilde_billigste_vindue` | Starttidspunkt for billigste forvarmningsvindue | timestamp |
| `sensor.billigste_varmekilde_fjernvarme_afkoling` | Live afkøling `ΔT = fremløb − retur` (tilgængelig når konfigureret) | `K` |
| `sensor.billigste_varmekilde_fjernvarme_rapport` | Rapportstatus (`god`, `acceptabel`, `lav`, `ikke_konfigureret`) med dags-/månedstal i attributter | — |

### Binære sensorer
| Entity ID | Beskrivelse |
|---|---|
| `binary_sensor.billigste_varmekilde_varmepumpe_billigst` | `on` når varmepumpen er foretrukket inkl. pris-margin/hysterese |
| `binary_sensor.billigste_varmekilde_forvarm_nu` | `on` i et lønsomt forvarmningsvindue (under maks. udetemp og ikke i ferie) |
| `binary_sensor.billigste_varmekilde_god_afkoling` | `on` når fjernvarmens afkøling opfylder mindstekravet |

### Kontakter og tal
| Entity ID | Beskrivelse |
|---|---|
| `switch.billigste_varmekilde_auto_skift` | Slår automatisk styring af varmepumper til/fra |
| `number.billigste_varmekilde_pris_margin` | Justerbar pris-margin i `%` (0–30 %) |
| `number.billigste_varmekilde_fjernvarme_pris` | Fast / fallback pris for primær varmekilde i `kr/kWh` |

---

## Tjenester (Services)

- `billigste_varmekilde.generate_report`: Opdaterer og returnerer struktureret dags- og månedsrapport for fjernvarme.
- `billigste_varmekilde.clear_pause`: Nulstiller aktiv manuel override-pause for en specifik varmepumpe eller alle enheder.
- `billigste_varmekilde.evaluate_now`: Gennemtvinger øjeblikkelig genberegning af økonomi og styring.

---

## Udvikling og test

```bash
pytest
ruff check .
```

## Licens

MIT — se [LICENSE](LICENSE).
