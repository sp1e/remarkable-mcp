# remarkable-mcp

Lokal MCP-server och några kommandon för en reMarkable som nås över USB eller Wi-Fi. Din egen Claude läser handskrivna
anteckningar och PDF:er, och kan lägga dokument på plattan eller svara med bläck. Inget moln och inget
Connect-abonnemang behövs.

Läsning, uppladdning och Riddle är provade på Paper Pure med OS 3.29.1.0 och `rmscene` 0.8.0. Se
[Provat på plattan](#provat-på-plattan).

## Verktyg

| Verktyg | Gör |
|---|---|
| `remarkable_lista` | Listar anteckningsböcker och PDF:er, senast ändrad först |
| `remarkable_sok` | Söker i titlar och sparad text |
| `remarkable_sida` | Hämtar en sida som bild i äkta färg, med PDF-sidan under, plus skriven och sparad text. Med `datum` kommer sidan ur tidsmaskinen |
| `remarkable_nytt` | Visar skrivna sidor som saknar aktuell sparad text, sida för sida |
| `remarkable_spara_text` | Sparar läst text lokalt på datorn |
| `remarkable_animera` | Skriver en sida som animerad SVG, drag för drag |
| `remarkable_ladda_upp` | Lägger en PDF eller EPUB ur utkorgen på plattan via USB-webben |
| `remarkable_historik` | Listar dagsbilder i tidsmaskinen, också av dokument som raderats på plattan |
| `remarkable_aterstall` | Lägger ett dokument som det såg ut en viss dag som PDF i utkorgen |
| `remarkable_skarm` | Visar det plattans skärm visar just nu, med menyer och öppen sida |
| `remarkable_inkorg` | Listar och läser anteckningar du skickat från plattan via mappen `Till Claude` |

## Kommandon

| Kommando | Gör |
|---|---|
| `remarkable-blad` | Beslutsblad och orderbok för HK-47: `skapa`, `las`, `aktiva`, `order`, `order-klar <sida>` |
| `remarkable-ritplatta` | Gör pennan till en Windows-penna med tryck och lutning. `--liggande` för liggande platta |
| `remarkable-riddle` | Du skriver i boken `Riddle`, och Claude svarar med bläck på sidan. `kalibrera` mäter pennans axlar, `kalibrera-skarm` skärmen, och `--pdf NAMN` svarar i en PDF:s marginal |
| `remarkable-prov` | Kontrollerar plattfakta efter en OS-uppdatering och säger vilken funktion som går sönder. `--alla` läser alla sidor, `--runda` skriver bara nytt OS och fel, `--skriv` ritar ett märke i öppna `Riddle` |
| `remarkable-tidsmaskin` | Sparar en dagsbild av de dokument som ändrats |
| `remarkable-demon` | Bygger och styr AB13-demonen: `bygg`, `installera`, `pennlogg`, `stoppa` |
| `remarkable-redo` | Kontrollerar steg 1–3 före provet med knappen: Xovi, demonens version och Riddle med `--demon`. Läser bara |
| `remarkable-skarm` | Sparar skärmen som PNG. `--live` öppnar en lokal sida som följer skärmen, `--takt` sätter sekunder mellan bilderna |
| `remarkable-viloskarm` | Ritar bilden som plattan visar när den somnar: `rita`, `uppdatera`, `montera`, `avmontera` |
| `remarkable-backup` | Kopierar Xovi, demonen och dokumenten till datorn före ändringar på plattan. Spärrade mappar och hemligheterna i `.config` och `.ssh` följer inte med |
| `remarkable-fargduk` | Ritar pennan live i färg i webbläsaren på `127.0.0.1`. `--ensam` låter demonen ta pennan, `--palett` lägger palettremsan på plattan |
| `remarkable-eink` | Visar ett fönster från datorn på plattan i AppLoad-appen Datorn: `--fonster TEXT`, `--liggande` |
| `remarkable-morgonblad` | Lägger en PDF med kalender, HK-47:s läge och väder på plattan |
| `remarkable-markdown` | Skriver varje bok med sparad text som en `.md`-fil |
| `remarkable-transkribera` | Det nattkörningen använder: `nya` ger olästa sidor som bilder, `klar <dokument> <sida>` sparar tolkningen |
| `remarkable-inkorg` | Tar emot böckerna i mappen `Till Claude` på plattan. `--vakta` bevakar mappen över kabel eller Wi-Fi |
| `remarkable-xovi-autostart` | `installera`, `ta-bort`, `status`, `slapp` och `godkann`, som släpper fram plattans OS-version när Xovi kör stabilt på den |

`remarkable-riddle` har också `--vakta` (väntar på plattan och startar om efter avbrott), `--diktera` (boken `Skriv` hamnar i
urklippet) och `--schack` (boken `Schack`). `remarkable-ritplatta --ensam` låter demonen ta pennan, så att plattan inte ritar.
`remarkable-blad` har `kalender` och `kalender-ics` för rader som "tors 14 tandläkare".

## Inkorgen

Lägg en anteckningsbok i mappen `Till Claude` på plattan, eller i en undermapp. `remarkable-inkorg --vakta` hämtar boken
när den legat oförändrad i en runda (15 s), så att den inte skickas medan du skriver. Varje skriven sida hamnar som
PNG i `~/.remarkable-mcp/inkorg/<datum tid> <titel>/`, din lokala Claude skriver av den till `anteckning.md`, och texten
blir sökbar med `remarkable_sok`. En sida vars text redan gäller skrivs inte av igen. Misslyckas avskriften ligger bilden
kvar och posten räknas som mottagen. Skapar du en ny bok direkt i mappen väntar vakten tills du skrivit på en sida, så
att ingen post med 0 sidor uppstår.

Plattan ändras aldrig. Boken ligger kvar i mappen, och `mottaget.json` i inkorgen håller reda på vilken version som
tagits emot. Ändrar du boken skickas den igen som en ny post. Med `REMARKABLE_INKORG_HK47` får HK-47 ett meddelande med
titel och sidantal, aldrig texten.

En runda läser bara plattans metadata: 0,4–1,1 s över Wi-Fi med 47 dokument. Plattans CPU låg på 3,1 % i vila och 1,4 %
med rundor var 15:e sekund, alltså inom bruset. Avskriften tog 8,4 s per sida.

## Skärmen

`remarkable_skarm` och `remarkable-skarm` läser skärmbilden ur appens minne över SSH. Överföringen tog 3,3 s med ledig dator och hela hämtningen 56 s när datorn gick på 100 % CPU. Bilden väger 0,2 MB packad. Inget skrivs till plattan.

Plattan vrider sidan efter hur du håller den, och projektet vrider bilden likadant enligt appens logg. Upp och ned är mätt. Liggande lägen är omätta, och bilden kan då ligga åt fel håll.

Du får bilden bara medan en tillåten bok är öppen. Projektet kontrollerar boken före och efter läsningen, och kastar bilden om boken bytts. Biblioteket nekas, eftersom det visar namnen i spärrade mappar. Den lokala sidan lyssnar bara på `127.0.0.1` och svarar bara på det värdnamnet eller `localhost`.

Spärren känner till den öppna boken och inget annat. En meny eller ett flyttfönster i en tillåten bok kan visa namn på andra dokument, och de namnen följer med i bilden.

## AB13-demonen

`demon\ab13.go` blir en statisk arm64-binär i `/home/root/ab13`. `remarkable-demon installera` bygger den och lägger den
på plattan, och kräver Go på datorn. Ingen tjänst installeras och rot-partitionen rörs inte.

- `remarkable-riddle --demon` läser penna, beröring och öppen bok över en enda SSH-uppkoppling och håller plattan vaken
  under sessionen. Låset går ut efter 60 sekunder om demonen dör, och demonen avslutar sig själv när uppkopplingen bryts.
- Med `--demon` skickar sudd i nedre högra hörnet frågan direkt.
- `remarkable-demon pennlogg` sparar dragens riktiga tider i högst 12 timmar, bara i tillåtna dokument. Ett drag skrivs
  först när nästa avläsning visar samma bok, och loggen rymmer högst 8 MiB per dokument. Med loggen och kalibreringen
  får `remarkable_animera` din takt, om minst 80 % av dragen går att para ihop.
- `remarkable-demon stoppa` stoppar pennloggen och alla demonprocesser.
- Du väljer själv hur svaret kommer:

  | Du vill ha | Gör så här |
  |---|---|
  | Svar med bläck under frågan | Lägg ned pennan och rör inte skärmen i 6 sekunder, eller sudda i sidans nedre högra hörn för svar direkt |
  | Svar som ny PDF | Dra nedåt från överkanten och tryck på den svarta rutan PDF i snabbinställningarna |

- Rutan PDF (`xovi/fragaClaude.qmd`) skapar `/run/ab13-fraga`. Demonen tar bort filen inom två sekunder och Riddle
  skickar det som står på sidan, också när fingret som öppnade menyn har rensat sidan i Riddles minne. Svaret kommer
  som PDF i plattans rotmapp ("Riddle svar" med datum och klockslag). Menyn står kvar efter trycket, och pennan får
  aldrig skriva i den. Rutan kräver Xovi (se nedan). Utan Xovi går samma signal att ge med `touch /run/ab13-fraga` över
  SSH.
- Rör du skärmen medan Claude tänker kommer svaret som PDF, eftersom pennan aldrig skriver medan någon rör skärmen.
- Bläcket sjunker in, som i dagboken i boken: när frågan skickas följer pennans baksida varje drag i frågan och suddar
  det, och svaret skrivs där frågan stod. Svaret sjunker in när nästa fråga skickas. Suddet följer bara Riddles och
  dina nya drag, så äldre anteckningar på sidan rörs bara där ett nytt drag korsar dem. Innan något suddas sparas
  frågan som bild och svaret som text i `<data>\riddle\arkiv`. Svar som kommer som PDF står inte på sidan och suddas
  aldrig. Bläcket sjunker bara in i boken Riddle, inte i PDF-marginalen.
- Riddle svarar alltid på brittisk engelska, också på en fråga på svenska, i rollen som Tom Riddles dagbok i
  Hemligheternas kammare: artig, vältalig och nyfiken på den som skriver. Rollen styr tonen. Fakta och råd ska stämma,
  dagboken ber aldrig om lösenord eller hemligheter och svarar sant på en allvarlig fråga om den är en AI. Handstilen är
  Hershey scriptc lutad framåt, en skrivstil med dubbla nedstreck.

Demonen läser indataenheterna och skriver aldrig till dem. Riddle utan `--demon` använder vägen med två `cat`-processer.

### Kontrollera plattan före provet med knappen

`remarkable-redo` läser tre saker på plattan och skriver OK eller vad som saknas, med kommandot som rättar det:

1. Xovi är laddat i appen (`LD_PRELOAD` i xochitl visar `xovi.so`), och `fragaClaude.qmd` i
   `/home/root/xovi/exthome/qt-resource-rebuilder/` är samma version som `xovi/fragaClaude.qmd` i repot. Skiljer de sig
   skriver skriptet `scp`-kommandot som lägger dit repots version.
2. Demonen är version 2 eller senare (`/home/root/ab13/ab13 version` skriver `ab13 2`). Version 2 hittar pennan och
   beröringen efter namn. En äldre demon saknar kommandot `version` och räknas som för gammal.
3. `remarkable-riddle --demon` är igång, vilket syns på plattan som processen `ab13 lyssna`.

Slutkoden är 0 när alla tre är OK, 1 när något saknas och 2 när plattan inte svarar. Gör så här vid plattan:

1. Koppla in plattan med USB-kabeln och väck den.
2. Öppna PowerShell i repomappen och kör:

   ```powershell
   .venv\Scripts\remarkable-redo.exe
   ```

3. Kör kommandot efter `Rätta med:` för första steget som säger SAKNAS. Steg 3 kör du i ett eget PowerShell-fönster
   som får stå öppet:

   ```powershell
   $env:REMARKABLE_SPARRADE_MAPPAR = "Jobb"; .venv\Scripts\remarkable-riddle.exe --demon
   ```

4. Kör `remarkable-redo` igen tills sista raden börjar med `Alla tre stegen är klara.`
5. Öppna boken `Riddle` och skriv frågan. Välj sedan enligt tabellen ovan: lägg ned pennan för bläck, eller tryck på
   rutan PDF inom 6 sekunder för en ny PDF.

Provat mot emulatorn 7 november 2026: före installationen flaggade skriptet den äldre demonen och Riddle. Efter
`remarkable-demon installera` och `remarkable-riddle --demon` gav steg 2 och 3 OK. Steg 1 visar SAKNAS i emulatorn,
eftersom den saknar Xovi.

Provat på plattan 8 november 2026: skriptet gav SAKNAS för alla tre stegen och OK efter `/home/root/xovi/start`,
`remarkable-demon installera` och `remarkable-riddle --demon`. En fråga på engelska fick svar med bläck på engelska, och
rutan i menyn (då med texten AI) gav svaret som PDF i rotmappen.

## Tidsmaskinen

`remarkable-tidsmaskin` hämtar ändrade anteckningsböcker och PDF:er till `<REMARKABLE_DATA>\tidsmaskin`, en bild per
dokument och dag. PDF-filen sparas en gång i `<REMARKABLE_DATA>\pdf`. Spärrade mappar och EPUB ingår inte. Dokument över
256 MiB hoppas över och namnges i svaret.

Spärren gäller också gamla bilder: flyttar du ett dokument till en spärrad mapp går dess bilder inte längre att läsa.
Plattan måste svara, eftersom spärren läser plattans metadata.

## Viloskärmen

Appen visar `/usr/share/remarkable/suspended.png` när plattan somnar (mätt på 3.29.1.0, 1404 x 1872). Rot-partitionen
är skrivskyddad, så `remarkable-viloskarm` lägger en egen bild i `/home/root/ab13/suspended.png`.

- `rita` sparar tavlan i `<REMARKABLE_DATA>\viloskarm\suspended.png`. `uppdatera` ritar och lägger den på plattan.
- Finns dagens datum i `<REMARKABLE_DATA>\viloskarm.json` visar tavlan den planen, till exempel
  `{"2026-11-27": {"rubrik": "Tirana", "rader": ["10.00 House of Leaves", "Lunch på Pazari i Ri"]}}`.
  Annars visar den läget i privata HK-47 (`REMARKABLE_HK47`, standard `http://127.0.0.1:4748`): antal droider,
  väntande förslag, nästa runda och veckans förbrukning. Förslagens text visas aldrig, eftersom alla ser bilden.
- `montera` lägger bilden över systembilden med `mount --bind`. Monteringen försvinner vid omstart, och `avmontera`
  tar bort den direkt. Det är en ändring i plattans system, så du kör den själv.
- `uppdatera` skriver över samma fil, så en monterad tavla byts utan ny montering. Plattan visar bilden som gällde när
  den somnade.

## HK-47-panelen

`remarkable-panel` kör en läsproxy på datorn (`http://127.0.0.1:4750/panel.json`) och öppnar en omvänd ssh-tunnel, så
att samma adress fungerar på plattan. Proxyn hämtar läget ur privata HK-47 (`REMARKABLE_HK47`, standard
`http://127.0.0.1:4748`) och svarar med droidernas namn och senaste rapporttid, rubrikerna på väntande förslag (högst
120 tecken), nästa runda, veckans förbrukning och nödläget. Rapporternas och chattens text följer aldrig med.

- Proxyn svarar bara på `GET /panel.json`. Andra metoder ger 405 och andra sökvägar 404, så plattan kan aldrig skicka
  order eller beslut till HK-47. Tunneln binder bara `127.0.0.1` på plattan.
- Tunneln faller när plattan somnar. `remarkable-panel` startar en ny var tionde sekund tills plattan svarar igen.
- `--utan-tunnel` kör bara proxyn, till exempel mot emulatorn.
- Appen i `appload/hk47-panel` visar läget och hämtar det igen varje minut. Bygg `resources.rcc` med
  `appload/hk47-panel/bygg.sh` (Qt6 `rcc` i Docker) och lägg `manifest.json`, `icon.png` och `resources.rcc` i
  `/home/root/xovi/exthome/appload/hk47-panel/`. Du öppnar appen under AppLoad i plattans meny.

## Xovi på plattan

Knappen och panelen kräver Xovi, som laddar tillägg i plattans app. Installationen ligger i `/home/root/xovi`. Mätt på
3.29.1.0 den 7 november 2026.

| Del | Version | sha512 (början) |
|---|---|---|
| asivery/xovi, `xovi-aarch64.so` | 0.3.3 | `0843529de6871c77` |
| asivery/rm-xovi-extensions, `xovi-ext-aarch64.tar.gz` | v19-23052026 | `42f02eb0b7363ec5` |
| asivery/rm-appload, `appload-aarch64.tar.gz` | 0.6.0 | `754c5add1c34e736` |

- I `/home/root/xovi/extensions.d` ligger `qt-resource-rebuilder.so`, `qt-command-executor.so` och `appload.so`.
- `qt-resource-rebuilder` behöver en hashtabell per OS-version. Bygg den med
  `echo | timeout 600 /home/root/xovi/rebuild_hashtable`, som startar om appen och väntar på att du låser upp.
  Efter en OS-uppdatering byggs tabellen om innan Xovi startas.
- Knappens fil läggs i `/home/root/xovi/exthome/qt-resource-rebuilder/`.
- `/home/root/xovi/start` startar Xovi för hand, och plattan låses då. `/home/root/xovi/stock` startar appen utan Xovi.
- Kontroll: `tr "\0" "\n" < /proc/$(pidof xochitl)/environ | grep LD_PRELOAD` ska visa `xovi.so`, och journalen för
  `xochitl` ska visa `Loading file fragaClaude.qmd` och `[AppLoad]: Loaded app root …/hk47-panel`.

### Autostart efter omstart

`remarkable-xovi-autostart installera` får plattan att starta Xovi själv när den startar. Enheten `ab13-xovi.service`
hamnar i rotfilsystemets `/etc/systemd/system`, eftersom `/etc` på plattan är ett överlager i RAM som töms vid omstart.
Rotfilsystemet görs skrivbart bara under installationen, och kommandot kontrollerar efteråt att det är skrivskyddat igen.

Skriptet `xovi/ab13-autostart.sh` har tre spärrar:

1. Xovi startar bara på 3.29.1.0. På en annan version får originalet starta orört.
2. Finns `/home/root/xovi/ingen-autostart` hoppar plattan över starten.
3. Kraschvakten väntar 30 s. Kör appen utan Xovi, har den startat om eller saknas den, återställer vakten originalet och
   skapar spärrfilen. Ett försök som avbröts av en omstart skapar också spärrfilen.

| Kommando | Gör |
|---|---|
| `remarkable-xovi-autostart installera` | Lägger skriptet i `/home/root/xovi` och enheten i rotfilsystemet |
| `remarkable-xovi-autostart ta-bort` | Tar bort enheten och skriptet |
| `remarkable-xovi-autostart status` | Visar enhet, aktivering, skript, spärr, rotfilsystemets läge och journalen |
| `remarkable-xovi-autostart slapp` | Tar bort spärrfilen efter att kraschvakten slagit till |

- En OS-uppdatering byter rotpartition och tar då bort enheten. Bygg om hashtabellen och kör `installera` igen.
- `remarkable-redo` visar spärren och kommandot som släpper den.
- Prov 8 november 2026: efter `systemctl reboot` stod `ab13-autostart: Xovi körs` i journalen efter 45 s, med
  `LD_PRELOAD=/home/root/xovi/xovi.so` och rotfilsystemet skrivskyddat.
- Säger installationen att rotfilsystemet inte är skrivskyddat: starta om plattan. Den monterar `/` skrivskyddat vid
  uppstart.

## Emulatorn

Emulatorn kommer från `renxida/paper-pure` (Paper Pure 3.27.2.2 i Docker). Checka ut den med `core.autocrlf=false`, och kör
sedan `remarkable-emulator laga <mapp>` en gång. Git på Windows utan symlänkrätt gör länkarna i
`emu/docker/units/*.wants` till textfiler, och då startar varken ssh, rmemud eller nätet. `laga` lägger in ett steg i
`emu/docker/boot.sh` som gör om dem till länkar vid varje start, så lagningen följer med när emulatorn byggs om.

Verktygen når emulatorn med `REMARKABLE_VARD=127.0.0.1`, `REMARKABLE_SSH_PORT=2222` och
`REMARKABLE_SSH_NYCKEL=<paper-pure>\emu\.ppemu\id_ed25519`. En annan port än 22 får en egen post i known_hosts
(`127.0.0.1:2222`), så plattans nyckel prövas aldrig mot emulatorn. Bygger du om emulatorn får den en ny nyckel:
ta bort den gamla med `ssh-keygen -R 127.0.0.1:2222`. Emulatorn saknar plattans spärrade mapp, så sätt
`REMARKABLE_SPARRADE_MAPPAR=-` där och bara där.

### Demonen och knappen i emulatorn

Provat 7 november 2026: `remarkable-demon installera` och `remarkable-riddle --demon` mot emulatorn, frågan "1+1="
ritad med emulatorns penna och `/run/ab13-fraga` skapad för hand. Demonen tog bort filen inom två sekunder och
Riddle skrev `Svar: skrivet`. Tre saker skiljer emulatorn från plattan:

- Pennan är `event1` och beröringen `event2` (plattan: `event2` och `event3`). Demonen läser därför enheternas namn i
  `/sys/class/input/event*/device/name` och faller tillbaka på plattans nummer.
- Demonen läser rmemuds FIFO:er, och en FIFO öppnas först när den får en skrivare. Demonen startar alltså först när
  pennan och ett finger har rört skärmen en gång.
- Emulatorn tar inte emot skrivningar till indataenheterna, så Riddles svar syns inte som bläck där. Det steget
  provas på plattan.

## Så skriver projektet till plattan

Servern och `Platta` kör bara läskommandon. Två vägar skriver, och ingen av dem rör `xochitl`-filerna direkt:

- **USB-webben** tar emot PDF och EPUB. Slå på den under Settings > Storage > USB web interface.
  MCP-verktyget laddar bara upp filer ur `<REMARKABLE_DATA>\utkorg`.
- **Pennhändelser** skrivs till `/dev/input/event2`. Plattans app ritar och sparar dem som vanliga streck.

## Riddle

1. Skapa en anteckningsbok som heter `Riddle` och öppna den.
2. Kör `remarkable-riddle kalibrera`. Plattan sparar märkena inom en halv minut, och boken får vara öppen.
3. Kör `remarkable-riddle`, öppna boken, skriv och lyft pennan ur räckhåll.

Efter 6 sekunders tystnad får din lokala Claude en bild av strecken, utan verktyg, MCP-servrar, instruktioner
och minne, i en tom mapp. Svaret skrivs under det du skrev.

- Skriptet frågar var 2:a sekund vilken bok som är öppen. Streck räknas först när `Riddle` syns öppen, och du
  tappar dem om du byter bok. Går det inte att avgöra händer ingenting.
- Skriptet kontrollerar boken igen före Claude och före skrivningen.
- Claude måste vara inloggad på det privata kontot, som `claude auth status` visar. Domänen står i
  `PRIVAT_DOMAN` i `riddle.py`.
- Ett finger på skärmen eller en riktig penna nära ytan avbryter, och sudd tar bort frågan. Skriver du vidare
  medan Claude tänker väntar svaret in dig.
- Utan kalibrering eller utan plats på sidan blir svaret en PDF via USB-webben.
- En trasig `penna.json` stoppar skriptet, så att pennan aldrig ritar på fel plats.
- Riddle svarar också med skisser: `linje`, `kurva`, `pil` och `text`, med koordinater från 0 till 1000 på varje axel.
  `skiss.py` avvisar allt annat. Då skrivs texten ändå, med en mening om att skissen saknas. På fem syntetiska sidor
  hamnade Claudes pilar i snitt 10 bildpunkter fel med rutnätet som bara finns i bilden till Claude, och som mest 30.
- Appens verktygsfält tar drag som börjar närmare vänsterkanten än 113 bildpunkter. Riddle håller 160.

### Riddle i en PDF

1. Håll plattan upprätt, öppna boken `Riddle` på en tom sida och kör `remarkable-riddle kalibrera-skarm`.
   Projektet ritar fyra kryss och letar upp dem i skärmbilden. Avbildningen sparas i `skarm.json` i datamappen.
2. Kör `remarkable-riddle --pdf "Albanien i lager"` och öppna PDF:en.
3. Skriv frågan i marginalen och lyft pennan.

Claude får skärmen med frågan inramad i rött och svarar med en mening på högst 15 ord. Svaret skrivs i 60 % av
den vanliga storleken, på den tomma ytan närmast under frågan, räknad ur
skärmbilden i rutor om 20 bildpunkter. Ytan håller 160 bildpunkter från vänsterkanten, 40 från högerkanten och 120
från toppen och botten. Zoom och panorering spelar ingen roll, eftersom allt räknas i skärmens koordinater.

- Utan `skarm.json` nekas PDF-läget. Kalibreringen kräver stående läge.
- Hittas ingen tom yta som rymmer svaret kommer det som PDF via USB-webben.
- Skärmbilden nekas när en spärrad bok är öppen, och då svarar Riddle inte.
- Kalibreringen kräver pennan i verktygsfältet. Med lassot valt blir kryssen markeringar, och kommandot säger det.
- Mätt på plattan 7/11: skärmkalibreringen stämde med pennkalibreringen på under en bildpunkt. I Albanienguiden
  läste Claude både den inringade texten och sidans tryck. Med tre meningar i full storlek blev svaren tio rader och
  kom som PDF, eftersom luckorna på sidorna var 80 till 190 bildpunkter höga. Med en mening i 60 % storlek fick
  svaret plats på två rader under frågan.
- Omätt på plattan: PDF-läget med plattan upp och ned.

## Krav

- Utvecklarläge på plattan och en SSH-nyckel installerad för `root`.
- Python 3.12 eller nyare och [uv](https://docs.astral.sh/uv/).
- Windows för `remarkable-ritplatta`. Kommandot `claude` på PATH för `remarkable-riddle`.

## Installera

```bash
uv sync
```

```bash
claude mcp add --scope local remarkable --env REMARKABLE_SPARRADE_MAPPAR="Jobb" -- "<repo>\.venv\Scripts\python.exe" -m remarkable_mcp.server
```

Kör kommandot i repomappen. `--scope local` gör servern synlig bara i sessioner som startas där, så att andra Claude-konton
på samma dator inte når plattan.

## Wi-Fi

1. Kör `rm-ssh-over-wlan on` på plattan och ge den en fast adress i routern.
2. Sätt `REMARKABLE_WLAN_VARD` till adressen i registreringen.

Varje anrop prövar USB först och Wi-Fi sedan. Adressen prövas mot plattans nyckel från USB, så en annan enhet på samma
adress nekas. Uppladdning, och därmed beslutsbladet, kräver fortfarande kabel. En sovande platta svarar inte på Wi-Fi.
Kör `rm-ssh-over-wlan off` innan du tar plattan till ett annat nät.

## Inställningar

| Miljövariabel | Betydelse | Standard |
|---|---|---|
| `REMARKABLE_SPARRADE_MAPPAR` | Kommaseparerade mappar som aldrig öppnas, eller `-` för ingen spärr. Hittas en mapp inte på plattan nekas alla anrop. | Krävs |
| `REMARKABLE_VARD` | Plattans adress över USB | `10.11.99.1` |
| `REMARKABLE_WLAN_VARD` | Plattans adress över Wi-Fi, prövas efter USB | ingen |
| `REMARKABLE_SSH_NYCKEL` | Privat nyckel | `~/.ssh/remarkable_ed25519` |
| `REMARKABLE_DATA` | Mapp för sparad text, cache, kalibrering och utkorg | `~/.remarkable-mcp` |
| `REMARKABLE_INKORG_HK47` | HK-47:s adress för inkorgens meddelanden, till exempel `http://127.0.0.1:4748` | inget meddelande |
| `REMARKABLE_INKORG_DROID` | Avsändarnamnet i HK-47 | `ReMark- AB13` |
| `REMARKABLE_GO` | Sökväg till `go` för `remarkable-demon` | `go` på PATH |
| `REMARKABLE_SSH` | Sökväg till `ssh`. Binären kan avgöra hastigheten: den tog 12,4 s per anrop från `C:\Program Files\Git`, 4,5 s från `System32\OpenSSH` och 1,0 s från en kopia utanför `Program Files` på samma dator | `ssh` på PATH |

## Begränsningar

- Sidorna ritas utan mallar som rader och rutor.
- Lager ankrade i skriven text placeras ungefärligt i höjdled.
- EPUB läses inte.
- Lutning är det som avslöjar en riktig penna under Riddles skrivning. Ger pennan ingen lutning blandas strecken.
- Servern tog 13 till 42 s att starta när datorn gick på 100 % CPU, nära MCP:s gräns på 30 s.
- Riddle svarar när plattan står upp eller upp och ned, aldrig när den ligger ned.

## Provat på plattan

Mätt 2026-11-07 på Paper Pure med OS 3.29.1.0:

- Läsning: 30 av 30 sidor i 15 dokument utan fel. Den spärrade mappen syntes inte, och en spärrad sida nekades.
- `redir` och `.content` för PDF. Filen får `redir` först när appen har bearbetat uppladdningen.
- PDF-skalan: en `.rm`-enhet är 72/226 punkt, och sidan stämmer mot plattans tumnagel.
- `stat -c` med `find -exec` och `dd` med `ibs` och `obs` i BusyBox.
- Öppen bok: `oppet_dokument` läser appens logg, eftersom appen inte håller dokumentfilerna öppna.
- Pennans axlar, injektion av drag och USB-webben.
- Riddle med injicerad fråga: 202 av 202 drag sparade, svaret skrivet på 38 s.
- En `.rm`-fil sparas 6 till 32 s efter skrivning med boken öppen, ibland senare.
- Skärmen: bilden ligger i appens minne direkt efter sista `/dev/dri/card0`-mappningen, 1404 x 1872 i BGRA. `remarkable-skarm` gav sidan med verktygsfält, zoom och färg.

Mätt 2026-11-21 på OS 3.30.0.108:

- Plattprovet: alla åtta funktioner ok, också skärmläsningen.
- Demonen version 4: 23 tick CPU per 30 s. Version 2 läste om appens logg varannan sekund och drog 270 tick.
- Pennlåset: `ab13 lyssna --grab` tog och släppte pennan på 2 s, och ingen process blev kvar.
- Plattan i vila med Riddle-vakten igång: 1 % CPU, belastning 0,01.
- Backupen: 229 filer, 94,4 MB, läst tillbaka och utan spärrade dokument.

Det här är inte provat:

- Xovi på 3.30. Hashtabellen måste byggas om, och det kräver lösenkoden på plattan.
- Färgduken, gesterna och palettremsan med riktig penna. Gesternas enheter och riktning är omätta.
- AppLoad-appen Datorn. Den är byggd och ligger på plattan, men AppLoad kräver Xovi.
- Schack och diktering mot plattan. Böckerna `Schack` och `Skriv` måste skapas först.

- Riktig penna genom Riddle. Pennan skriver i boken, men Riddle var stoppad när det provades.
- Om en riktig penna alltid ger lutningshändelser.
- Riktig penna i `remarkable-ritplatta`, som har klarat ett svävprov i Windows utan klick.
- Låst platta. Koden räknar den som stängd bok.
- Byte mellan böcker via flikar.
- Skärmen med låst platta och i biblioteket. Koden nekar båda om appens logg visar att boken stängts.

## Tester

```bash
uv run pytest
```
