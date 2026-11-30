# YouTube Music for Lyrion / Logitech Media Server

An unofficial YouTube Music plugin for **Lyrion Music Server / Logitech Media Server 8.0+ on Linux**.
It was built for the **RTI MS-3** (Fusion Research OMS) music streamer and its RTI driver, but it runs on any
Lyrion server on 32-bit ARM (armv7), 64-bit ARM (aarch64) or x86-64.

*Svenska: se [README.sv.md](README.sv.md).*

## Features

- **Browse your library:** Search, Liked songs, Quick picks, your playlists, albums (including ones you saved/bookmarked in the app), artists, recently played and the YouTube Music home recommendations.
- **Sign in from Lyrion's own settings page.** You paste one cookie line from your browser; there is no separate app or login server.
- **Fast playback:** songs usually start in 4–7 seconds on an RTI MS-3. The next two songs are prepared in the background, so skipping is quick. Seeking works.
- **Light on the CPU:** audio is YouTube's own AAC stream, repackaged without re-encoding.
- **Self-maintaining:** an *Update YouTube components* button fetches the latest yt-dlp and ytmusicapi whenever YouTube changes something.
- **Made for RTI / OMS, all optional:**
  - covers that RTI can show, in lists, *Target Cover* and *Now Playing*, for YouTube Music **and** other services (Spotify/Spotty, DI.FM, Qobuz, …);
  - YouTube Music can sit directly on RTI's **Home** page;
  - **DI.FM** can be shown as an app, so it can go on the Home page too;
  - a proper icon for **Internet Radio** on the Home page.

## Requirements

- Lyrion Music Server / Logitech Media Server **8.0 or newer**, on **Linux**.
- A YouTube Music account. A free account works; Premium gives you everything without ads or limits.
- Internet access from the server, on the first start and afterwards.
- About 300 MB of free space in Lyrion's cache folder.

## Installation

1. Open Lyrion's web page, normally `http://<server-ip>:9000`, and go to **Settings → Manage Plugins**.
2. At the bottom, under **Additional Repositories**, add:
   ```
   https://raw.githubusercontent.com/AVITPro/lms-youtubemusic/main/repo.xml
   ```
3. Click **Apply**. **YouTube Music** now appears in the plugin list. Tick it and click **Apply** again.
4. Restart Lyrion when it asks you to.
5. **The first start takes a few minutes.** The plugin downloads its own Python runtime (python-build-standalone) into Lyrion's cache folder, plus yt-dlp and ytmusicapi. On x86-64 and aarch64 it also downloads Node.js. Nothing is installed in the system itself. Progress is shown at the top of the plugin's settings page: **Settings → Manage Plugins → YouTube Music → Settings**. Wait until it says **Helper: ready**.

**Updates:** new versions show up under **Settings → Manage Plugins** like any other plugin. GitHub and Lyrion cache the plugin list for a few minutes, so if a new version doesn't appear, wait a moment and restart Lyrion.

## Signing in

You do this once, on a computer with Chrome, Edge or Firefox:

1. Open **https://music.youtube.com** and make sure you are signed in.
2. Open the developer tools: press **F12**. On laptops where F12 is a media key, use **Fn+F12** or **Ctrl+Shift+I**.
3. Open the **Network** tab and type `browse` in the filter box.
4. Click anything in YouTube Music, for example *Library*, so that a `browse?…` request appears. Click that row.
5. Under **Request Headers**, find the **cookie** line and copy its value, the long text after `cookie:`.
6. In Lyrion, go to **Settings → Manage Plugins → YouTube Music → Settings**. Paste the value into the sign-in box and click **Sign in**.
   You can also paste *all* the request headers; the plugin picks out what it needs.

The status should now show **Account: signed in**.

> **Treat the cookie like a password.** It gives access to your Google account. Don't post it anywhere or send it to anyone.
> It stays valid for months. If YouTube Music stops showing your library, sign in again the same way. Signing out of all
> devices in your Google account also invalidates it.

## Using it

YouTube Music appears in Lyrion under **My Apps** (or under **Radio**, if you choose that in the settings), and in every control app that uses Lyrion's menus.

| Menu | What it is |
|---|---|
| Search | Songs, albums, artists and playlists |
| Liked songs | Your liked music |
| Quick picks | The "Quick picks" suggestions from the app's home screen |
| My playlists | Your own and saved playlists (including *Episodes for Later*) |
| My albums | Albums in your library; albums you **bookmark** in the app show up here |
| My artists | Artists you follow / have in your library |
| Recently played | Your history |
| Home / recommended | All the shelves of the app's home screen |

Lists are kept for 10 minutes, so something you just added in the app can take a few minutes to show up.
Albums and playlists can be saved as Lyrion favorites.

## Settings

Under **Settings → Manage Plugins → YouTube Music → Settings**:

| Setting | Default | What it does |
|---|---|---|
| Sign in / Sign out | | See above. |
| Update YouTube components | | Downloads the latest yt-dlp and ytmusicapi and restarts the helper. Use it if songs stop playing. |
| Restart helper | | Restarts the plugin's background helper, not Lyrion itself. |
| Show in menu | My Apps | Where YouTube Music appears: *My Apps* or *Internet Radio*. **Keep My Apps for RTI's Home page** (see below). Restart Lyrion after changing. |
| Cover size for RTI | Now Playing 300 px, Lists 212 px | Size of the square covers sent to RTI / OMS. |
| Covers for other services | On | Also sends Spotify, DI.FM, Qobuz and other services' covers to RTI / OMS in the form it can show. |
| DI.FM as an app | On | Also lists the DI.FM plugin under My Apps, with its own icon, menu and login, so it can go on RTI's Home page. |
| Icons for RTI Home | On | Gives *Internet Radio* its own icon on RTI's Home page. It replaces Lyrion's `html/images/radio.png`. |
| Helper port | 9723 | Local port between Lyrion and the helper (127.0.0.1 only). Only change it if 9723 is already taken. |

## RTI MS-3 / Fusion Research OMS integration

The RTI Music driver shows the MS-3's Home menu, which is normally Spotify, My Music, Favorites and Internet Radio.

### 1. Put YouTube Music (and DI.FM) on RTI's Home page

The **Custom Home** dialog in *RTI Music Configuration* only offers whole categories (Internet Radio, Favorites, My Apps, …).
That gives you two options.

**Option A – with the dialog only:**

1. Keep **Show in menu** on **My Apps** (the default).
2. In *RTI Music Configuration → Custom Home*, add **My Apps** and click **Save**.

You reach YouTube Music in RTI through Home → My Apps → YouTube Music.

**Option B – YouTube Music directly on Home (advanced):**

The MS-3 stores Custom Home as XML, and the configuration utility uses the same small HTTP API shown here.
Apps can be added as `/service/<app>`, for example `/service/ytmusic` for YouTube Music and `/service/difmapp` for DI.FM via this plugin.
Radio entries such as `/radio/di` are **not** accepted on Home; that is why the plugin can show DI.FM as an app.

Keep **Show in menu** on **My Apps**. Then, from any computer on the same network:

```sh
MS3=192.168.1.180          # your MS-3's IP address

# 1. back up the current setting
curl -s "http://$MS3:9720/oms/api/1/manage/customhome_viaapi?action=fetch" > customhome-backup.xml

# 2. write the new Home menu (the Default list applies to all players without their own list)
cat > customhome.xml <<'EOF'
<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<Configuration><customhome>
 <customhome_list mac="" name="Default" short_circuit="false">
  <customhome_entry><name>Spotify</name><path>/service/spotty</path></customhome_entry>
  <customhome_entry><name>YouTube Music</name><path>/service/ytmusic</path></customhome_entry>
  <customhome_entry><name>DI.FM</name><path>/service/difmapp</path></customhome_entry>
  <customhome_entry><name>My Music</name><path>/local</path></customhome_entry>
  <customhome_entry><name>Favorites</name><path>/favorite</path></customhome_entry>
  <customhome_entry><name>Internet Radio</name><path>/radio</path></customhome_entry>
 </customhome_list>
</customhome></Configuration>
EOF
curl -s -X POST -H "Content-Type: text/xml" --data-binary @customhome.xml \
     "http://$MS3:9720/oms/api/1/manage/customhome_viaapi?action=store"

# 3. check what a player now sees on Home
curl -s "http://$MS3:9720/oms/api/1/control/lms?action=browse&path=/&start=0&count=-1&mac=<player-mac>"
```

- Your backup lists the players' MAC addresses (`mac="…"`). If you have per-player lists, keep those `<customhome_list>` elements in the file you store.
- To undo, store `customhome-backup.xml` the same way, or save Custom Home again in *RTI Music Configuration*.
- **Saving Custom Home in RTI Music Configuration afterwards may overwrite these entries.**

This API is undocumented and used at your own risk. It is the same one the configuration utility uses.

### 2. Covers in Integration Designer

- Covers in browse lists need **Allow Images** ticked on the item list (*Button Properties → Item List*).
- For **Now Playing** and **Target Cover** images, set *Dynamic Image → Scaling* to **Preserve Aspect**. With **None**, RTI shows the picture pixel for pixel and crops it.
- Then set the plugin's **Cover size for RTI** roughly to the size of your image buttons for the sharpest result.

## Troubleshooting

| Problem | What to do |
|---|---|
| Status stays at "downloading …" / "installing …" | Check that the server can reach github.com, pypi.org and files.pythonhosted.org. The log (see below) shows the step. |
| "Sign in failed" | Copy the **cookie** value again from a `browse` request while signed in. It has to contain `SAPISID`. |
| Library is empty / not signed in any more | Sign in again; the cookie has expired. |
| Songs stop playing or fail | Click **Update YouTube components**. YouTube changes things often, and yt-dlp follows quickly. |
| The first song after a restart is slow | Normal: the helper starts up and resolves the first song. Later songs are prepared in advance. |
| A new plugin version doesn't show up | Wait 5 minutes and restart Lyrion, which reloads the plugin list. |

Logs:

- **Helper log:** `youtubemusic-helper.log` in Lyrion's log folder (on the MS-3: `/var/log/squeezeboxserver/`). The last lines are also on the settings page under **Show helper log**.
- **Lyrion's log:** *Settings → Advanced → Logging*, category `plugin.youtubemusic`.

## How it works (short)

- The Perl plugin is a normal Lyrion `OPMLBased` app plus a `ytmusic://` protocol handler.
- A small Python helper runs on `127.0.0.1:9723` and does the YouTube work:
  - [ytmusicapi](https://github.com/sigma67/ytmusicapi) for your library and search;
  - [yt-dlp](https://github.com/yt-dlp/yt-dlp) to find the audio stream (YouTube's AAC, itag 140);
  - pure-Python repackaging of the stream from MP4/DASH to ADTS AAC, which Lyrion and squeezelite play like any AAC stream.
- yt-dlp first asks YouTube with a client that doesn't need JavaScript, which is fast. Only if that fails does it use the full web player. For that it uses Node.js ≥ 22, or on old 32-bit ARM systems like the MS-3 a bundled static [QuickJS-ng](https://github.com/quickjs-ng/quickjs) (MIT, see `helper/bin/armv7l/`).
- Python comes from [python-build-standalone](https://github.com/astral-sh/python-build-standalone). It needs only glibc 2.17, so it runs on old firmware such as Debian 10 / Raspbian Buster.

## Disclaimer

This project is **not affiliated with, endorsed by or supported by Google, YouTube, RTI or Fusion Research**.
It uses unofficial interfaces that can change at any time. Use it with your own account, for your own personal listening,
and in line with YouTube's terms of service. Provided as is, without warranty.
