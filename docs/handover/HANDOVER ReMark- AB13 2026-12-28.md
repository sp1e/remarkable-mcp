# HANDOVER ReMark- AB13 2026-12-28

`%USERPROFILE%` är hemmappen på datorn. Repot är publikt: skriv inga jobbnamn, anteckningar, nycklar eller personliga sökvägar i det.

## Läget nu

- Repo: https://github.com/sp1e/remarkable-mcp, gren `main`. Inga öppna PR:er när filen skrevs.
- Senaste kodändring: `3594152`, kalendern (PR 7). Därefter har `0e2579c` skrivit om README på engelska och tagit bort personliga sökvägar. `src` och `tests` är desamma i båda.
- Plattan är en reMarkable Paper Pure. Senast mätta OS-version är 3.30.0.108 (november 2026).
- "Kalender 2026–2027" ligger på plattan. Den slutar 31 december 2027.
- 1 111 tester var gröna 2026-11-24. De är inte omkörda 2026-12-28, eftersom ingen kod har ändrats.
- Plattan svarade varken över USB eller Wi-Fi 2026-12-28 kl. 08.20.

## PR 7, kalendern

https://github.com/sp1e/remarkable-mcp/pull/7 är mergad 2026-11-24 som `3594152`. `remarkable-kalender` bygger en länkad PDF på 477 sidor för 23 november 2026 till 31 december 2027.

Länkar provade på plattan: översikt till dag, flik till månad och fliken Ö. Datumremsan, veckolänkarna och pilarna är provade i emulatorn.

## De sju fynden från slutgranskningen

Kontrollerade mot `main` 2026-12-28. Ett är löst, ett är delvis löst och fem är kvar.

| # | Fynd | Läge |
|---|---|---|
| 1 | Namn i månadsrutan blir 16–17 bildpunkter och kan svämma över i reservtypsnittet Vera | Kvar |
| 2 | Veckonummer utan länk har samma grå som veckonummer med länk | Kvar |
| 3 | Knappen upp till månaden på veckosidan saknar test | Kvar |
| 4 | `TTFError` från en trasig typsnittsfil fångas inte (`kalender_pdf.py:444`) | Kvar |
| 5 | Oanvända namn i `kalender_pdf.py` | Delvis: `VERKTYGSFALT_PX` och `MIN_LANK_PX` är oanvända, och `_vecka` och `_dag` har parametern `plan` kvar. `BREDD_PX` och `HOJD_PX` används nu |
| 6 | README saknar en rad om `remarkable-kalender` | Löst i `0e2579c` |
| 7 | `test_kor_laddar_upp_nar_det_ombeds` bygger om hela PDF:en | Kvar |

## Väntar på ägaren

1. **Claude-knappen** i plattans snabbinställningar: prova den på OS 3.30. Knappfilen `xovi/fragaClaude.qmd` är gjord för 3.29.1.0.
2. **Böckerna `Schack` och `Skriv`:** skapa dem på plattan och prova `remarkable-riddle --schack` och `--diktera`. Ingen av dem är provad med riktig penna.
3. **`remarkable-viloskarm montera`:** ja eller nej. Den lägger tavlan över plattans viloskärm. Alla som ser plattan kan läsa den, och monteringen försvinner vid omstart.
4. **HK-47 på :4747 eller :4748:** `beslutsblad.py:40` pekar på 4747. Morgonbladet, panelen, viloskärmen och inkorgen pekar på 4748. Vilken ska besluten gå till?

## Synka på en annan dator

Första gången:

```powershell
git clone https://github.com/sp1e/remarkable-mcp.git "$env:USERPROFILE\Claude\remarkable-mcp"
```

```powershell
uv sync --project "$env:USERPROFILE\Claude\remarkable-mcp"
```

Finns klonen redan:

```powershell
git -C "$env:USERPROFILE\Claude\remarkable-mcp" pull --ff-only
```

Kontroll: den här filen finns i `docs\handover` i klonen.

Kör Riddle eller inkorgens vakt på datorn: stoppa dem före `uv sync`, annars låser de filer i `.venv`.

Följer inte med i git:

- MCP-registreringen och den spärrade mappen. Kommandot står under Install i README.
- SSH-nyckeln till plattan. Skapa en ny på den andra datorn.
- `~/.remarkable-mcp`: sparad text, kalibrering, tidsmaskin, utkorg och startfiler.
- Schemaläggarens aktiviteter för inkorgen och Riddle.
- `DESIGN.md`, `PRODUCT.md` och `.impeccable/`, som ligger ospårade i klonen på den här datorn.

## Nästa steg

1. Åtgärda fynd 1–5 och 7 i en egen PR.
2. Ta emot svaren på de fyra frågorna ovan.
3. Kör `remarkable-prov` efter nästa OS-uppdatering.
4. Bygg en ny årgång med `remarkable-kalender` före 31 december 2027.

Uppdaterad: 2026-12-28
