# remarkable-mcp

Lokal MCP-server som låter din egen Claude läsa handskrivna anteckningar från en reMarkable över USB.
Servern hämtar sidorna över SSH och ritar dem som bilder. Claude läser handskriften och kan spara texten
lokalt på datorn, så att den går att söka i. Inget moln och inget Connect-abonnemang behövs.

Provad på Paper Pure med OS 3.29.1.0 och `rmscene` 0.8.0.

## Verktyg

| Verktyg | Gör |
|---|---|
| `remarkable_lista` | Listar anteckningsböckerna, senast ändrad först |
| `remarkable_sok` | Söker i titlar och sparad text |
| `remarkable_sida` | Hämtar en sida som bild, plus skriven och sparad text |
| `remarkable_nytt` | Visar skrivna sidor som saknar aktuell sparad text |
| `remarkable_spara_text` | Sparar läst text lokalt på datorn |

Servern kör bara läskommandon mot plattan. PDF:er och e-böcker hoppas över.

## Krav

- Utvecklarläge på plattan och en SSH-nyckel installerad för `root`.
- Python 3.12 eller nyare och [uv](https://docs.astral.sh/uv/).

## Installera

```bash
uv sync
```

```bash
claude mcp add --scope user remarkable --env REMARKABLE_SPARRADE_MAPPAR="Jobb" -- "<repo>\.venv\Scripts\python.exe" -m remarkable_mcp.server
```

## Inställningar

| Miljövariabel | Betydelse | Standard |
|---|---|---|
| `REMARKABLE_SPARRADE_MAPPAR` | Kommaseparerade mappar som servern aldrig öppnar, eller `-` för ingen spärr. Hittas en mapp inte på plattan nekas alla anrop. | Krävs |
| `REMARKABLE_VARD` | Plattans adress | `10.11.99.1` |
| `REMARKABLE_SSH_NYCKEL` | Privat nyckel | `~/.ssh/remarkable_ed25519` |
| `REMARKABLE_DATA` | Mapp för sparad text | `%LOCALAPPDATA%\remarkable-mcp` |

## Begränsningar

- Sidorna ritas i gråskala utan mallar som rader och rutor.
- Lager ankrade i skriven text placeras ungefärligt i höjdled.
- `remarkable_nytt` följer ändringar per dokument, så en ändrad sida flaggar hela dokumentet.

## Tester

```bash
uv run pytest
```
