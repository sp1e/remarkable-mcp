# Kalendern på plattan: design

2026-11-23 · Kort design (ett nytt kommando och en PDF)

## Syfte

Simon vill ha en kalender som "bara ska existera lokalt i min remarkable" och fungera utan kabel, Wi-Fi och
synk. Den täcker 23 november 2026 till och med 31 december 2027. Simon skriver i den med pennan och hoppar
mellan översikt, månad, vecka och dag med fingret.

## Mål

- Vilken dag som helst nås med högst två tryck, oavsett vilken sida som är öppen.
- Svenska konventioner: måndag först, veckonummer enligt ISO 8601, röda dagar med namn, svenska namn med å, ä och ö.
- Lugn typografi för e-ink: svart text, tunna grå linjer, tryckytor på minst 10 mm.

## Inte med

- Synk, händelser ur ICS eller Outlook, påminnelser.
- Markering av dagens datum. En PDF vet inte vilken dag det är.
- Xovi och AppLoad.

## Får inte hända

- Länkar som är för små för fingret eller som hamnar under plattans verktygsfält till vänster (skärm-x under 113).
- Sidor som vänds långsamt.
- Skrivning i xochitl-filerna på plattan.

## Upplägg som vägdes

| Upplägg | Ger | Kostar | Beslut |
|---|---|---|---|
| Länkad PDF | Fungerar i plattans vanliga läsare, utan nät, efter omstarter och OS-uppdateringar | Vet inte vilken dag det är; händelser skrivs för hand | **Valt** (mitt val, Simon lämnade formatet åt mig) |
| App i AppLoad | Kan markera i dag och ta emot händelser | Kräver Xovi, som startas om efter varje omstart och byggs om vid varje OS-uppdatering | Strukit |
| Bok med egna mallar | Plattans egen anteckningsbok | Mallarna ligger på den skrivskyddade systempartitionen; inga länkar mellan dagar | Strukit |

## Sidorna (mitt val)

Stående format, 1404 × 1872 bildpunkter (447,3 × 596,4 punkt vid 226 dpi). Omkring 477 sidor:

1. **Översikt (1 sida).** November och december 2026 och årets tolv månader 2027 som småmånader. Månadsnamnet
   leder till månadssidan, varje datum till dagsidan och varje veckonummer till veckosidan.
2. **Månadssidor (14).** Rutnät måndag till söndag med veckonummer i en kolumn till vänster. Varje ruta har datum,
   namnet på en röd dag och plats för några ord, och leder till dagsidan. Dagarna 1–22 november 2026 visas gråa
   och saknar länk.
3. **Veckosidor (58).** Vecka 48 2026 till vecka 52 2027 (2026 har 53 veckor). Åtta rutor i två kolumner: sju dagar
   och en ruta för anteckningar. Dagens rubrik leder till dagsidan. Vecka 52 2027 visar 1–2 januari 2028 gråa.
4. **Dagsidor (404).** Rubrik med veckodag, datum, veckonummer och röd dag. Till vänster timmar 07–22, till höger
   Att göra med rutor och Anteckningar med linjer.

**Navigering på varje sida:** en list längs högerkanten med Översikt och fjorton månadsflikar (N D | J F M A M J J
A S O N D), omkring 120 bildpunkter höga och 90 breda. Vecko- och dagsidor har också Föregående, Nästa och en
länk upp till veckan eller månaden.

**Röda dagar:** de svenska helgdagarna, med påsken räknad fram. Söndagar och helgdagar får fet datumsiffra.
Julafton, midsommarafton och nyårsafton visas med namn och normal vikt.

## Hur den byggs (mitt val)

- Nytt kommando `remarkable-kalender` och modulen `kalender.py` i `remarkable-mcp`.
- Vektor-PDF med interna länkar, byggd med `reportlab` (nytt beroende). `uv sync` körs med vakterna och
  `.venv`-processerna stoppade, och efteråt ska det finnas 20 `remarkable-*.exe` plus den nya.
- Ett TrueType-typsnitt med å, ä och ö bäddas in i filen.
- Filen skrivs till `~/.remarkable-mcp/utkorg/Kalender 2026–2027.pdf`.

**Till plattan en gång:** filen behöver komma till plattan en gång, med kabel genom USB-webben (`ladda_upp`) eller
genom att Simon drar in den i reMarkable-appen på datorn. Därefter behöver kalendern ingen anslutning.

## Kontroll

1. Test först (TDD): röda dagar 2026–2027, veckonummer vid årsskiftena, sidantal, exakt en dagsida per datum,
   varje länk pekar på en sida som finns.
2. Sidor renderas med `pypdfium2` till PNG i 1404 × 1872 och granskas: översikt, en månad, en vecka, en dag.
3. **Prov på plattan före bygget:** en PDF på tre sidor med länkar. Simon trycker på länkarna. Interna PDF-länkar
   är inte uppmätta på plattans OS 3.30.
4. Hela kalendern på plattan: Simon går översikt → månad → vecka → dag och tillbaka, och ser hur lång tid
   en sidvändning tar.

**Om länkarna inte fungerar på plattan:** samma PDF utan länkar, med sidnummer i varje ruta, så att Simon hoppar
med plattans sidväljare.

## Åt byggaren

Typsnitt, linjetjocklek, gråtoner, radavstånd och exakta mått inom ramarna ovan.
