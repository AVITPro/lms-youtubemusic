# YouTube Music för Lyrion / Logitech Media Server

Ett inofficiellt YouTube Music-plugin för **Lyrion Music Server / Logitech Media Server 8.0+ på Linux**.
Det är byggt för **RTI MS-3** (Fusion Research OMS) och RTI:s drivrutin, men fungerar på alla Lyrion-servrar
på 32-bitars ARM, 64-bitars ARM och x86-64.

*English: see [README.md](README.md). Den engelska guiden är mer utförlig.*

## Installation

1. Öppna Lyrions webbsida (`http://<serverns-ip>:9000`) och gå till **Settings → Manage Plugins**.
2. Lägg till följande längst ner under **Additional Repositories**:
   `https://raw.githubusercontent.com/AVITPro/lms-youtubemusic/main/repo.xml`
3. Klicka **Apply**. Bocka sedan i **YouTube Music**, klicka **Apply** igen och starta om Lyrion.
4. Första starten tar några minuter, eftersom pluginet laddar ner en egen Python, yt-dlp och ytmusicapi till Lyrions cache-mapp.
   Vänta tills inställningssidan visar **Helper: ready**.

## Logga in

1. Öppna **music.youtube.com** inloggad i Chrome, Edge eller Firefox på en dator.
2. Tryck **F12** (eller **Fn+F12** / **Ctrl+Shift+I**). Gå till fliken **Network** och skriv `browse` i filtret.
3. Klicka på något i YouTube Music. Klicka sedan på raden `browse?…`.
4. Kopiera värdet på raden **cookie** under **Request Headers**.
5. Klistra in det på pluginets inställningssida och klicka **Sign in**.

**Behandla cookien som ett lösenord.** Dela den inte med någon.

## RTI

- Ha **Visa i menyn** på **Mina appar**, vilket är standard. Då kan YouTube Music ligga direkt på RTI:s Home-sida
  som `/service/ytmusic`. Se avsnittet *RTI MS-3 / Fusion Research OMS integration* i den engelska guiden.
- **DI.FM som app** gör att DI.FM kan ligga på Home som `/service/difmapp`.
- I Integration Designer:
  - Bocka i **Allow Images** på listan.
  - Sätt **Scaling: Preserve Aspect** på bilderna för Now Playing och Target Cover.

## Felsökning

- Om låtar slutar spela: klicka **Update YouTube components**.
- Om biblioteket blir tomt: logga in igen.
- Hjälptjänstens logg heter `youtubemusic-helper.log` och ligger i Lyrions loggmapp. Den syns också på inställningssidan.

Pluginet har ingen koppling till Google, YouTube, RTI eller Fusion Research. Använd det med ditt eget konto, för eget bruk.
