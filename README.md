# YouTube Music för Lyrion / Logitech Media Server

Plugin för Lyrion (Logitech Media Server) 8.0 och senare på Linux. Den är byggd för RTI MS-3 och andra streamers med 32-bitars ARM, men fungerar också på 64-bitars ARM och x86.

* Sök, gillade låtar, dina spellistor, album och artister, nyligen spelat och rekommendationer.
* Inloggningen görs på pluginets inställningssida i Lyrion.
* Ljudet spelas som AAC direkt från YouTube, utan omkodning, så processorn belastas lite.
* Nästa låtar förbereds i bakgrunden, så att låtbyten går snabbt.
* "Uppdatera YouTube-komponenter" på inställningssidan hämtar senaste yt-dlp och ytmusicapi när YouTube har ändrat något.

## Installation

1. Lyrion → **Inställningar → Plugins** (Settings → Manage Plugins).
2. Längst ner under **Ytterligare förråd** (Additional Repositories), lägg till:
   `https://raw.githubusercontent.com/AVITPro/lms-youtubemusic/main/repo.xml`
3. Klicka **Verkställ**, bocka i **YouTube Music** i listan, klicka **Verkställ** och starta om Lyrion.
4. Första starten tar några minuter. Pluginet hämtar en egen Python (python-build-standalone), yt-dlp, ytmusicapi och Node.js till Lyrions cache-mapp. Status visas på inställningssidan.

## Inloggning

1. Öppna music.youtube.com inloggad i Chrome eller Firefox på en dator.
2. Tryck **F12**, välj fliken **Network**, skriv `browse` i filtret och klicka på en POST-rad.
3. Kopiera alla **Request Headers** (raden `cookie` måste finnas med).
4. Klistra in dem under Inställningar → Plugins → YouTube Music → **Logga in**.

## Felsökning

* Hjälptjänstens logg ligger i Lyrions loggmapp: `youtubemusic-helper.log`.
* Lyrions egen logg: Inställningar → Avancerat → Loggning, kategorin `plugin.youtubemusic`.
* Om låtar slutar spela: klicka på **Uppdatera YouTube-komponenter**.

## Utveckling

```
python3 tests/test_mp4adts.py     # AAC-ompackning och spolning (kräver ffmpeg)
python3 tests/test_helper.py      # hjälptjänsten från början till slut, med låtsade bibliotek
./build.sh <användare> <repo>     # bygger dist/YouTubeMusic-<ver>.zip och repo.xml
```

YouTube Music nås via inofficiella gränssnitt (ytmusicapi och yt-dlp) och kan sluta fungera när YouTube ändrar något, tills komponenterna har uppdaterats.
