# radio-lxst

Internet radio over [Reticulum](https://reticulum.network). Put a web radio stream, a folder of music or a live sound card input on the air, and listeners tune in by **calling** the station, like a phone call, with [LXST](https://pypi.org/project/lxst/): from the radio-lxst player, Sideband, Columba or rnphone.

Version 0.9 · [Reticulum License](LICENSE)

**Install guide (PDF):** [English](docs/radio-lxst_Install_Guide_EN.pdf) · [Italiano](docs/radio-lxst_Guida_Installazione_IT.pdf) - Windows, Linux, Raspberry Pi, Android, station and player, themes, Sideband/Columba/rnphone, LXMF commands, remote administration (admins, commands by message, the remote control), updates and common errors.

| Station | Player | Remote control |
|---|---|---|
| ![station](screenshots/station.png) | ![player](screenshots/player.png) | ![remote control](screenshots/remote.png) |

## What it does

- **Server**: plays an existing stream (Icecast, Shoutcast, Zeno, any http audio) a folder with its subfolders (shuffle, next track, fade, crossfade, beatmix, gap removal) or a live input (mic, line in, VB-Cable, an SDR app, Loopback of what the PC plays), with volume and limiter. Many listeners at once, each on its own encrypted Reticulum Link (each one costs ~28 kbit/s of upload: set listener slots to cap it; when full, new callers get "busy"). Announces itself so players can find it.
- **Player**: list of the stations heard on the network, a steady 3 s buffer, volume, output device, and the station's name, listeners and track during the call.
- **Compatible**: any LXST phone (Sideband, rnphone) can listen too, it just calls the station's Call ID.

## Quickstart

You need Python 3.10+ and a working Reticulum setup (if `rnsd` is running the programs use it, otherwise they start Reticulum with your `~/.reticulum` config). The server also needs [ffmpeg](https://ffmpeg.org).

### Windows

```
pip install -r requirements.txt
winget install Gyan.FFmpeg
```

- Server: double click `radio-gui.bat`, choose the source in **Input**, press **On air**, copy the **Call ID**.
- Player: double click `client-gui.bat`, paste the Call ID (or double click a station in the list), press **Play**.

### Linux (Debian/Ubuntu)

```
sudo apt install python3-pip python3-tk
sudo apt install --no-install-recommends ffmpeg
pip install -r requirements.txt --break-system-packages
python3 radio_gui.py           # server
python3 radio_client_gui.py    # player
```

The player plays through PulseAudio or PipeWire. If `pip` fails on `pycodec2` (pulled in by `lxst`, not used here): `sudo apt install libcodec2-dev` and retry.

### Android

Player only (Android 7+), with its own Reticulum inside: no Python or Sideband needed.

1. On the phone, download `radio-lxst-player-0.9.apk` from the [Releases](../../releases) and open it (allow installs from your browser or file manager).
2. Open the app: the first time it makes its identity and LXMF stamp (a few minutes, once). It connects by itself to a public node and the stations show up as they announce.
3. Press **Play** on a station. To update, install the new APK over the old one: stations, favourites and settings stay.

- **Player**: display, Play/Stop, Mute, Next, Random, favourite star, volume, quality (SHQ, STEADY, HQ, MQ...), buffer, **Heard today** (tap = that station again, long press = copy the title).
- **Stations**: tap = listen, long press = favourites, copy Call ID or addresses, Forget. **Chat**: the station's RRC room. **Commands**: LXMF messages and the Admin row. **More**: Settings, My stats, Log (**Share log**), Status, About.
- The notification has Play/Stop, Mute, Next, Random and Quit; a strip at the bottom of the other pages too.
- **Settings**: your name, theme and theme editor (the same as on the PC), Leveler, station options, Reticulum interfaces (ready to use; **+ Backbone interface**, **+ Local network**, or the config file by hand), identity (Copy key, Import, New), **Save backup...** / **Restore...** (identity, stations, favourites, chat hubs, settings in one file).
- **Screen off**: let the app run without battery limits (tap the yellow warning, or Settings > Battery settings), or Android slows it down and the audio skips.
- **RNode over Bluetooth** (LoRa) is experimental: it connects, but LoRa is too slow for music.

## Terminal

Server (also fine on a headless box):

```
python radio_lxst.py --url https://example.com/live.mp3 --name "My Radio"
python radio_lxst.py --folder ~/music --shuffle --mix 5 --trim-silence --name "My Radio"
python radio_lxst.py --list-inputs
python radio_lxst.py --input "CABLE Output" --name "My Radio"
python radio_lxst.py --settings settings.json   # same setup as the GUI
```

Folder options: `--fade SEC` (fade in/out of each track), `--mix SEC` (crossfade, wins over fade between tracks), `--trim-silence` (cut the silence at start and end of tracks, and gaps longer than 20 s inside them), `--beatmix BEATS` (mix on the beat, see Beatmix below), `--loop-out`, `--loop-in`, `--loop BEATS`, `--loop-times N` (Beatmix loops), `--normalize LUFS` (same loudness for every track, -18 to -8).

Options: `--slots N` (max listeners at once, 0 = no limit), `--announce-every MIN` (default 120), `--no-lxmf`, `--lxmf-every HOURS`, `--gain DB`, `--ceiling DBFS`, `--no-limiter`, `--phone-any`, `--frame-ms 60|120`, `--identity FILE`, `--rnsconfig DIR`.

Same setup as the GUI: `python radio_lxst.py --settings settings.json` (options given on the line win). Relative paths in the file are taken from its folder. More stations at once: one settings file each, with its own `identity` (own Call ID and storage), started with `python radio_gui.py other.json` or `--settings other.json`. A second station on the same identity folder does not start.

Control a running terminal station from another terminal on the same machine (everything the GUI does: on air, stop, announce, source, next, seek, playlist, folder options, volume, output, replies, log):

```
python radio_lxst.py --settings settings.json --ctl            # prompt, help lists the commands (full list below)
python radio_lxst.py --settings settings.json --ctl next       # one command
python radio_lxst.py --settings settings.json --ctl play 12
python radio_lxst.py --settings settings.json --ctl slots 5      # listener slots, live (0 = no limit)
python radio_lxst.py --settings settings.json --ctl audiocheck 5 # master out every 5 s (default 2), Enter or Ctrl+C stops
python radio_lxst.py --settings settings.json --stats          # statistics (also with the GUI station)
nc -U storage/ctl.sock                                         # Linux: same text commands with netcat
```

Use the same `--settings` (or `--identity`) as the station. Changes are saved in its settings file. The channel is local only: a Unix socket in the identity folder (owner only) on Linux and Mac, 127.0.0.1 with a token in `ctl.json` on Windows (send `auth TOKEN` first). The station prints all its addresses at start, `id` shows them again. `identity export FILE`, `identity import FILE|TEXT` and `identity new` work as in Settings (backup, then restart); terminal only, never by LXMF. Started with no source, it waits off air for one (`source folder PATH`, then `onair`). Only a station started from the terminal opens the channel (the GUI station has its buttons; `--stats` works with both). Plain text lines, so `nc` works too; `quit` leaves the station running, `shutdown` stops it.

<details><summary>All <code>--ctl</code> commands (same as <code>help</code>)</summary>

<!-- ctl-help -->
```
Station
  help [SECTION]             all of it, or one section: station source folder playlist output master page chat replies
  status                     what is on air, listeners, settings
  onair | start              go on air (on air: switch to the source set)
  stop                       go off air, listeners are cut off
  announce                   announce now (one every 10 min at most)
  id                         call ID and addresses
  identity                   addresses and the identity file
  identity export FILE       save it (FILE.txt = base32; relative = identity folder): keep it private
  identity import FILE|TEXT  use another one (raw, hex, base32, base64), the old one goes to identity_backups, restart
  identity new               a new identity, the old one goes to identity_backups, restart
  listeners                  who is listening, numbered for kick/ban
  kick N|CALLID              cut a listener off (can call again)
  ban N|CALLID | unban CALLID | banned   keep a listener out (banned = the list)
  restart                    restart the station: no new announce, the track on air goes on
  version                    this version, and the one on GitHub
  stats                      statistics, this run and all time, most played tracks, top listeners
  stats clear top            most played starts again from zero (the playlist keeps its play counts)
  log [N]                    last N log lines (default 30)
  follow                     new log lines as they come (Enter to stop)
  watch [S]                  status every S seconds (default 5, Enter to stop)
  audiocheck [S]             master out every S seconds (default 2): peaks, LUFS, limiter, normalize
  admin                      LXMF addresses that can send these commands by message
  admin add HASH | admin remove HASH   (set-admin HASH = admin add)
  remote                     what the remote control window may do
  remote shutdown on|off     let it shut the station down (terminal only, never by LXMF)
  save FILE                  write all settings to FILE (start later with --settings FILE)
  shutdown                   stop the station and quit the program
  quit                       close this connection, the station keeps going
Source
  source                     the source set
  source url URL | source folder PATH | source input DEVICE
  folders                    folders used before, numbered: source folder N (also remote and LXMF)
  inputs                     input devices
  switch                     put the source set on air now, listeners stay
  next                       next track (folder)
  seek M:SS                  jump in the track on air (folder)
Folder options (from the next track)
  shuffle on|off   fade on|off|SEC   mix on|off|SEC   trim on|off
  beatmix on|off|BEATS (8 16 32 64 128)   loop out on|off   loop in on|off
  loop beats 4|8|16   loop times 4|8|16
  jingles                    settings and the next one to play
  jingles on|off   jingles every N (1-99 tracks)   jingles order name|random
  jingles folder PATH        audio files played between the tracks (read again as they change)
  jingles show on|off        in the list as tracks (numbered, moved like them), or a clean list
  jingles remove N           take out the jingle after track N, or skip the next one there
  jingles add N              a jingle at random from the folder after track N, in the list
  jingles minutes N          stream URL: a jingle every N minutes (1-240), the stream goes down under it
Playlist (TRACKS = numbers from list, 3-7, 2,5,9 or part of a name)
  list [FROM [COUNT]]        tracks, > = on air, ~ = mixing, * = played since start
  find TEXT                  tracks with TEXT in the name
  play TRACK                 play now (off air: goes on air with the folder)
  queue TRACKS               play after the track on air
  remove TRACKS              out of the list, files stay on disk
  clear yes                  empty the list (files stay, add the folder to get it back)
  move TRACKS up|down [N] | move TRACK to POS
  add PATH                   add a file or a folder from anywhere
  import PLAYLIST            add the tracks of a .m3u .m3u8 .pls .xspf .wpl .asx (skips URLs, missing, not supported)
  added                      files and folders added
  unadd N|PATH               forget an added file or folder
  unplayed TRACKS            clear the played mark
  reshuffle                  shuffle the list now
  sort KEY [desc]            KEY: name bpm len plays fresh last random
  bpm TRACKS                 analyse the BPM again
  rescan                     read the folder again
  confirm on|off             ask before Play now / Next track changes the track on air (GUI)
Schedule (shows at set times, while on air)
  schedule                   the list and what is on / next
  schedule add DAYS HH:MM END PATH [SHOW NAME]   DAYS daily|mon-fri|sat-sun|mon,wed,...;
                             END HH:MM or "end" (when the file / every track of the folder has played)
  schedule remove|on|off N   schedule now N (start it now)   schedule stop (back to the station source)
Output
  volume DB (-24..12)   limiter on|off   ceiling DB (-12..0)   normalize on|off|LUFS (-18..-8)
  show TEXT | show off       transmission name, before the track: "SHOW | track" (live)
  hide on|off                hide titles: listeners, chat, LXMF see only the show name
  name TEXT   slots N (0 = no limit)   quality steady|high (live)   phone60 on|off
  announce start on|off   announce every MIN (0 = off, min 20)   autostart on|off (GUI)
  lxmf on|off   lxmf every HOURS   lxmf admin on|off (commands by message from the admins)
  monitor on|off   monitor device NAME|default   outputs
Master out (before volume and limiter, live)
  master                     the chain and what it does now
  master on|off              the whole master DSP (limiter and normalize stay as they are)
  master presets | master preset NAME   a ready chain: Light Balanced Clear Modern Tape master Vinyl Soft Dance
                             Rock Ambient Talk CD quality Radio broadcast Streaming platform Multipurpose
  master lowcut on|off   master highcut on|off   (30 Hz, 20 kHz)
  master mono on|off|HZ (60..200)   bass in mono under HZ (default 120)
  master width PERCENT (0..200)   stereo width, 100 = as it is, 0 = mono
  master eq on|off | master eq PRESET | master eq G1 G2 G3 G4 G5 G6 G7   (60 150 400 1k 3k 6k 12k Hz, -12..12 dB)
                             presets: Flat Warm Bright Loudness Bass boost Voice Fix MP3
  master leveler on|off | master leveler target LUFS (-24..-8) | range DB (1..18) | speed slow|medium|fast
  master comp on|off | master comp PRESET (Gentle Radio Punchy Heavy)
  master comp thr DB | ratio N | attack MS | release MS | makeup DB   (any of them, one line)
  master comp bands 1|3      one compressor, or three bands (150 Hz, 3 kHz) with their own settings
  master mb PRESET (Gentle Radio Clear Loud) | master mb low|mid|high thr DB ratio N gain DB
  master deess on|off|DB (-50..-10)   de-esser threshold (default -30)
  master sat on|off | master sat DRIVE (0..100)
  master set KEY VALUE       one setting by name, VALUE as JSON (what the remote window sends)
NomadNet page
  page                       page state, node address
  page on|off                serve it as a NomadNet node
  page announce MIN          minutes between node announces (default 360, min 60)
  page name TEXT | page name default   node name (default: the station name in capitals)
  page file on|off | page file PATH   also write it to a .mu file (PATH from the terminal only)
  page text TEXT             the About text (\n = new line), page text clear
  page colors NAME           Sunset Ocean Neon Forest Amber Rainbow Ice Mono
  page center all|header     centre the whole page, or only the header and the footer
  page stats on|off   page top on|off (most played)   page chat on|off   page auto|custom (custom = the page edited by hand)
  page ifaces                interfaces of the RNS config
  page iface NAME on|off [ADDRESS]   show one (TCP server needs its public address, host or host:port)
  page show                  the page as served
RRC chat room
  chat                       room state, hub, who is in, last lines
  chat on|off                join the room on the hub
  chat hub HASH              the RRC hub (rrc.hub address)
  chat hubs                  hubs saved and heard
  chat hub save|forget [HASH]   keep a hub in the list or take it out (no HASH = the hub set)
  chat room NAME | chat room default   room name (default: the station name, letters and digits)
  chat topic TEXT | chat topic default   topic (default: the station name)
  chat lock on|off           only the station changes the topic
  chat np off|track|MIN      now playing in the room: never, each track, every MIN minutes (min 5)
  chat greet on|off          a line when a listener tunes in
  chat cmds on|off           answer !commands in the room (!help lists them)
  chat say TEXT              write in the room as the station (/... = hub command)
Replies (LXMF autoresponder and RRC room lines)
  replies                    keys, + = custom
  reply KEY                  show it
  reply KEY TEXT             set it (\n = new line), reply KEY default = back to default
```
<!-- /ctl-help -->

</details>

Playlist at the `--ctl` prompt (paths with spaces in quotes):

```
list                          # numbered tracks, > = on air
add "/music/new album"        # a folder or a file from anywhere, the files stay where they are
add /music/one.mp3
remove 3-7                    # out of the list, files stay on disk
clear yes                     # empty the list, the track on air plays to its end
add /music                    # the playlist folder again: its tracks come back
import ~/mix.m3u              # the tracks of a playlist file (.m3u .pls .xspf .wpl .asx)
added / unadd N               # files and folders added, forget one
```

An empty list on air stays silent; a track added plays within 10 s.

`audiocheck` prints, for the last S seconds of what goes on air: peak L/R in dBFS, loudness in LUFS (3 s short-term, and over S) and dB RMS (3 s), volume, limiter (idle, or how much of the time it acted and by how many dB) and Normalize (target, loudness of the track on air, gain it gets, or off).

Player:

```
python radio_client.py <Call ID>
python radio_client.py --list 60      # wait 60 s for station announces
python radio_client.py <Call ID> --cmd status   # send a command, print the reply
```

Options: `--quality SHQ|STEADY|HQ|MQ|LBW|VLBW|ULBW`, `--buffer SEC`, `--volume DB`, `--device NAME`, `--nick NAME`.

On Linux use `python3`.

## Using the GUIs

Server:
- **Input**: stream URL, folder or line input (pick the device from the list, **Refresh** after plugging one in). The folder is read with all its subfolders. **Fade in/out** (default 3 s), **Mix tracks** (crossfade, default 5 s, wins over fade between tracks) and **Remove gaps** change from the next track, also on air. **Beatmix** (experimental, not always in time: fine for fun, not for a real live show; 8 to 128 beats, default 32) tries to mix like a DJ when both tracks have a BPM: the next track starts on a bar of the one playing, stretched to its tempo (pitch kept, at most 8%), so the beats fall together: it comes up over the first half of the mix, the old one goes down over the second half; after the mix the new one slides back to its own tempo. Before each mix the start of the new track is test-rendered and its kicks lined up with the old one. **Loop out** repeats 4, 8 or 16 beats of the old track from the mix point, **Loop in** the first beats of the new one, 4, 8 or 16 times; then the new track goes on. **Next track** and **Play now** also beatmix, on the first bar 2 s or more ahead. Turned on while on air, it works from the end of the next track. While two tracks are mixed (Beatmix or Mix) the station progress bar blinks amber and both tracks turn amber in the Playlist. With Beatmix on, the Log gets one line per change of track (tempos, stretch, beats found, or why it fell back to Mix/Fade) and, after the mix, how far apart the kicks of the two tracks were heard; the same lines go to `storage/beatmix.jsonl`. Tracks without a BPM, or too far apart, get Mix or Fade. With Beatmix on, Remove gaps cuts only the start and the end of tracks with a BPM. With a folder the display shows a progress bar of the track (elapsed, time left and length under it, from ffprobe), the player shows it too, in time with what it plays. Click the station bar to jump in the track (not during a mix); a click at the very end lands just before the mix, to try mixes without waiting. With a stream or line input the box shows a scrolling text instead: `HTTP STREAM: name` (the stream icy-name, or the URL) or `LINE INPUT: device` on the station, `LIVE STREAMING: name` on the player (the stream name only, never the URL or the device). If the stream sends the track title (StreamTitle, read every 20 s) it is added: `Live streaming - title`, also in the player track line, status replies and on-air messages; otherwise plain `Live streaming`. **Switch now** changes source on air, listeners stay connected: the old source keeps playing while the new one connects (no gap), then they crossfade (Mix seconds, else Fade, else a quick cut).
- **Jingles** (Input, folder playlist only): a folder of jingles, one played every N tracks (1 to 99), **By name** in turn or **Random** (all of them once before one comes again). They mix or fade like the tracks (no beatmix), are not marked as played, not counted in Stats and not said in the RRC room. The folder is read again as you add or remove files. **Show in playlist** puts them in the list as numbered ♪ tracks: drag them like any track, **Remove** takes one out (no new one in its place). The list holds as many ahead as the folder has jingles; a played one moves forward. Changing every N or the order places them again; off keeps the list clean.
- **Playlist**: the tracks of the folder set in Input (subfolders included), the one on air marked ▶. Drag a track or use ▲ ▼ beside the list to move it, **Queue next** puts it after the one on air, **Play now** (or double click) fades to it (if the station is off it asks, then goes on air; does nothing while a stream or line input is on air; with **Ask before changing track on air** it asks first, also for **Next track now**), **Next track now** skips to the next one, **Shuffle** and **Sort** (drop-down: title, BPM, length, plays, not played yet, last played, random) reorder the list once, **Rescan** reads the folder again (and the added ones). **+ Files** and **+ Folder** add tracks from anywhere: they stay where they are, only the playlist keeps them; **+ Playlist** adds the tracks of a playlist file (.m3u, .m3u8, .pls, .xspf, .wpl, .asx), skipping web links, missing files and formats the station cannot play (the Log says how many); **Remove** takes the selected tracks out of the list, the files on disk are not touched (a track of the folder comes back if you add it again with **+ Files**); **Clear** empties the list (asks first, files stay on disk), **+ Folder** on the playlist folder brings it back. **Played** marks the tracks aired since the station started (**Set unplayed** clears the mark), **Plays** and **Last played** are kept in `storage/played.json`, **Length** in `storage/bpm.json`. **BPM** is measured in the background, one track at a time (numpy only, cached in `storage/bpm.json`); **Detect BPM** measures the selected tracks again. Changes work on air. Your order is saved in `storage/playlist.json` and used at every On air (also by the terminal server): new files go to the end, removed ones drop out. **Shuffle every round** in Input mixes the list again each time it starts over. **Search** (Ctrl+F) shows only the tracks whose name or folder has all the words typed, with their own numbers: select them (Ctrl+A = all) and Remove, Queue next or Play now; tracks are not moved while searching, Esc or ✕ brings the whole list back.

![station playlist](screenshots/station_playlist.png)

- **Schedule** (after Playlist): shows at set times, while on air. Each show has days, a start time, a file or a folder (optional shuffle) and a show name used as transmission name while it plays. At its start it crossfades in over the track on air. It ends at a set time, or when it has played (the file, or every track of the folder once). Then the station goes back to its own source: a folder goes on with the track after the one the show cut (that same track again if it had just started). **Start now** and **End show now** for a try; switching source by hand ends the show. Saved in `storage/schedule.json`. Terminal and LXMF: `schedule` commands (`schedule add` only from the terminal).

- **Theme** (top right): 20 looks (Classic, Dark, Light, Amber, Blue Night, Synthwave, On Air Red, Nord, Sepia, Matrix, High Contrast, Ocean, Sunset, 8-bit Blue, Ice, Forest, Pocket Green, Cyberpunk, Mint, XMAS with snow on the display), changed at once: listeners stay on. The player has it next to Your name.

![themes](screenshots/themes.png)

- **UI size** (after Theme, station, player and remote): 100% to 200%, everything grows together (text, display, lists). **Auto** takes the size of the desktop (a 2560x1440 screen at 150% gets 150%). Changed at once, saved.
- **Spectrum** (next to Theme, station and player): bar analyser of the audio on the display, 30 Hz to 22 kHz. Untick it to save CPU on a small PC or a Pi.
- **Waveform** (station, next to Spectrum): the shape of the track on air above the progress bar, played part lit; click it to jump in the track, like the bar. Worked out by ffmpeg in a second or two when the track starts (until then a thin line). Untick it for the plain bar.
- **Lyrics** (player, off by default): the words of the song heard, from [LRCLIB](https://lrclib.net). The player looks them up itself, only while the box is ticked (artist, title and length go to lrclib.net); the station sends nothing. In the display (two rows under the bar: the line sung now and the next one) or in a window with the whole text (**WINDOW »** in the display, **In the display** in the window) or both (**Both**, kept for the next time); closing the window moves them to the display, only the **Lyrics** box turns them off. Tracks from a folder follow the song; a text without timing follows it by estimate (**~**), streams get the text going by. A translation after the original (an [English] header) is shown under each line. **Sync** -0.5 / +0.5 s if the lines come late or early (**− 0 +** in the display too). The timing comes from the LRCLIB users who uploaded the text: it follows the song only when their version is the one on air, while a live version, a remix or an edit with other timing will drift. With the right title and a well-made text the lines are spot on. **Search...** looks by artist and title by hand, **Use this one** keeps the choice for that track. Your own `Artist - Title.lrc` or `.txt` in `storage/lyrics/` comes first. Found texts are kept in `storage/lyrics_cache/`, misses are asked again after 3 days.
- **List columns**: Listeners and Stations fit their content; drag a column edge to set your width (kept), double click the edge to make it fit again. In the Playlist Track fills the window until you drag it: then it keeps your width, even wider than the window (the list scrolls sideways); hover on a cut title to read it whole. Long lists show a scrollbar.
- **Stations order** (player): favourites, then subscribed stations, then the others, each by name; going on or off air moves nothing. A thin line closes the favourites.
- **Forget stations off air** (player, on by default, 6 hours): stations off air or silent for longer leave the list, so no more status and path requests go out for them; favourites, subscribed stations and the one playing stay. A new announce lists them again.
- The player keeps its window size and place.
- **Display meters**: L/R peak meters in dB (-48 to 0 dBFS, every audio frame counted), amber line = limiter ceiling. VOL in dB, LIM = limiter gain reduction now in dB, OUT = loudness on air in LUFS (3 s), below it in dB RMS (3 s, no weighting: a different scale, usually 1-3 dB under the LUFS), then dBFS pk = the highest peak of the last 1.5 s, the number of the VU peak line. Frequencies under the spectrum, dB at its left (bar level, 0 = loud); yellow caps = peak of each bar (1.5 s), dashed line = limiter ceiling (station); GR = limiter gain reduction strip (full = 12 dB). The waveform is drawn at the level going on air (volume and Normalize included): dashed line = limiter ceiling, amber = peaks the limiter will hold, red ticks above = where it acted.
- **Edit** (next to Theme, station, player and remote): theme editor. Start from a theme, then take the colours, fonts, progress bar and effect from different themes, change any colour (**Randomize colours** for new colours only, **Randomize** for everything), and save it with a name (Custom1, Custom2...). Custom themes show in the Theme menu of all three windows and are kept in `custom_themes.json`. **Export** saves a theme to a file to share, **Import** loads one (or a whole `custom_themes.json`) after checking it is a valid theme. **Copy** puts the theme on the clipboard as text, **Paste** loads a copied one. Share yours in [Discussions > Themes](https://github.com/fr33n0w/radio-lxst/discussions/categories/themes): Copy, then paste it in the form with a screenshot. The editor also has more bars (dots, slider, gradient, steps, ecg, ascii, tape) and effects (stars, scanlines, fireflies, aurora, notes, vinyl, drops).
- **Effects** (station and player): the progress bar takes the style of the theme: LED segments (On Air Red, Amber, Sepia), 8-bit blocks (8-bit Blue, Pocket Green), neon tube (Synthwave, Cyberpunk, Sunset), falling glyphs (Matrix), water (Ocean, Ice, Blue Night, Forest), candy cane (XMAS); the other themes keep the plain bar. Some themes also get an effect behind the display: digital rain (Matrix), sun and grid (Synthwave), glitches (Cyberpunk), glowing lamp on air (On Air Red), bubbles (Ocean), snow (XMAS). Untick it for the plain bar and no effects.
- **Settings**: station name, **Transmission name** (show or playlist on air, changed live: players, status replies, page and chat see `NAME | track`; empty or **Off** = just the track; terminal and LXMF: `show TEXT`, `show off`), **Hide titles** (players, status replies, `!now`, LXMF and the page show only the transmission name, `!last` and `!top` too; with no transmission name `!now` and `!last` give no answer, the tab warns; `hide on|off`), quality, announce on air and every N minutes (20 at least), go on air at start. One announce every 10 minutes at most, Announce now included: one asked sooner waits for the 10 minutes and goes out if the station is still on air. Stop asks for confirmation, then sends no announce. **Next track now** (after Stop) skips to the next track of the folder on air, like the one in Playlist: it asks first when **Ask before changing** is on. **Restart** (last button) asks too, then opens the station again without a new announce: listeners are back in a few seconds. **LXMF**: autoresponder and subscriber messages on or off, LXMF address announced every N hours (1 at least, default 3), admin commands by message on or off. **Identity**: Call ID, LXST, LXMF and NomadNet addresses (click to copy). **Export...** saves the identity file (a .txt name = base32 text), **Copy base32** puts it in the clipboard: keep both private. **Import...** (file) and **Paste** take raw, hex, base32 or base64; **New** makes a fresh one. Each asks first, saves the old identity in `identity_backups` next to it and restarts the station: new Call ID and addresses, announce stamps made again (a few minutes, in the background).
- **Replies**: two sections. **LXMF messages**: what the station answers to each command (help, info, status, subscribe, unsubscribe, any other message, the on-air message). **RRC chat room**: the answers to the room commands and the lines the station writes there (now playing, listener tuned in with `{who}`, on air, restarting, off air), one line each. Placeholders like `{name}`, `{listeners}`, `{now_playing}` are filled when sent; `{page}` adds the NomadNet page line while the node is on. Empty or **Default** = the built-in text. `link` and `!link` are fixed: they always send the addresses and the link to this repo. Saved in `storage/replies.json`, used by the terminal server too (`reply rrc_now TEXT`).
- **NomadNet**: a page that presents the station, header and footer centred (or all of it, **Centre the whole page**): the name in big coloured letters (8 colour sets), Radio status with ON AIR or OFF AIR, the track, listeners, your About text, how to listen (Call ID, players, LXMF link, the RRC chat room and hub if on, **RRC chat** to hide it, a link to the page itself), the stats (most played only if you tick it) and the GitHub links, visits today and in all at the bottom. Pick the interfaces of your Reticulum config to list (hosts the station connects to, TCP server with its public address, RNode with its radio settings) so listeners can reach the station in one hop. **Serve the station page as a NomadNet node**: a node on the station identity, page made fresh at each visit (30 a minute at most); announced every 360 minutes by default (60 at least), on air or not, one more stamp at the first start (made in the background, the tab shows it, then the node announces once). **Node name**: empty = the station name in capitals. **Also write it to a file**: a .mu every minute for a NomadNet node of yours. **Preview** shows it, **Edit page...** lets you write your own (ASCII header, anything): placeholders like `{now}` or `{listeners}` keep it live, saved in `storage/page.mu`; **Use the automatic page** goes back. Terminal and LXMF: `page` commands (`help` lists them).
- **Stats**: this run and all time: running and on-air time, listens, different listeners, peak, listening time, radio-lxst players and phones, tracks played, data sent, subscribes, messages, plus the most played tracks (**Clear most played** starts them again from zero, here and on the page) and the **Top listeners** under them (listening time, all time, only listeners who sent a name: the same list as `!toplisteners` in the room). Saved every minute in `storage/stats.json`, counts only (listeners are told apart by a salted hash, no names). The same table with `--stats` or `stats` at the `--ctl` prompt; with the GUI station running `--stats` shows the all-time totals of the last save.
- **Listeners**: who is tuned in (with the name from their LXMF announce, when known, (admin) after it for an admin, and a ✓ in Sub if subscribed), the app in Client (radio-lxst with its version, phone for Sideband/Columba/rnphone, older client for radio-lxst 0.7 or rBrowser), quality, time, kbit/s. Right click: copy, Kick, Ban.
- **RRC Chat**: the station joins a room on an RRC hub (rrcd) and stays in it, so listeners chat together with rBrowser2 or any RRC client. Pick the hub from the list (hubs heard announcing, plus the ones you **Save**) or paste its address. The room is named after the station (letters and digits) unless you type one. The first time the station founds and registers the room, then sets its topic (empty = the station name); **Lock the topic** = only the station changes it. If someone else already owns that room, the tab says so: pick another name. Messages show in the tab, write below and press Enter (`/` = hub command). Optional: **Now playing** in the room at each track or every N minutes, a line when a listener tunes in (only with someone in the room). The station says in the room when it goes on air, restarts or goes off air. **Answer !commands** (the topic then ends with "| !help for commands"): anyone in the room can write `!now` (or `!track`, `!np`), `!last` (tracks before), `!status` (or `!uptime`), `!listeners`, `!toplisteners` (or `!fans`: who listened longest, only listeners who sent a name, all time, kept in `storage/top_listeners.json`), `!stats`, `!top` (most played, only with **Most played** on in NomadNet), `!info`, `!link`, `!page` (NomadNet page), `!help` and the station answers in the room (one every 3 s per user, 20 a minute in all, past that a "try again in N s" once; no subscribe, that stays on LXMF, and no admin commands). Who is in the room and how many are on the right. **Text size** sets the size of the chat text (11 by default, the same in the player); the chat colours stay readable in every theme. The room is on the NomadNet page and in the `info` reply. Needs `cbor2` (in requirements.txt). Terminal and LXMF: `chat` commands.

![station RRC chat](screenshots/station_chat.png)

- Volume and limiter work live; the display shows how much the limiter pulls down.
- **Normalize** (folder only): every track is brought to the same loudness, -18 to -8 LUFS (-14 like streaming services, -8 for a hotter master). The loudness of each track is measured in the background with the BPM; it changes from the next track. Quiet tracks are raised at most 12 dB, the limiter holds the peaks, so near -8 the result can stay a little under the target. OUT on the station display shows the loudness going on air (LUFS short-term, 3 s, K-weighted like the track measure) to check it. The Gain dB column of the playlist shows what each track gets; Volume is added after, so -11 with Volume -1.5 lands near -12.5.
- **MASTER OUT** (last tab): the final polish of the stream, live, before Volume and the limiter: **Low cut** 30 Hz and **High cut** 20 kHz, **Mono bass** (the bass under 60-200 Hz in mono: tighter, better on phones) and stereo **Width**, a 7-band **EQ** with presets (Warm, Bright, Loudness, Bass boost, Voice, Fix MP3) and its curve, a **Leveler** (slow AGC: brings the last 3 s to a target loudness, so loud and quiet tracks end up alike; it holds in pauses and fades), a **De-esser** for sharp S sounds, a **Compressor** with one band or **3 bands** (under 150 Hz, up to 3 kHz, above) with presets or your own settings and their gain reduction, a light **Saturator**. Limiter and Normalize are here too. Not sure what all this does? Pick a **Preset** for the whole chain (Light, Balanced, Clear, Modern, Tape master, Vinyl, Soft, Dance, Rock, Ambient, Talk, CD quality at -10 LUFS, Radio broadcast and Streaming platform at -14, Multipurpose): light touches, measured on real tracks so they land on their loudness without pushing the limiter. **Master DSP** (in the tab and as a button after Restart) turns the whole chain off and on live, limiter and normalize stay as they are. All off by default; `master` at the `--ctl` prompt and by LXMF does the same.

![MASTER OUT](screenshots/station_master.png)

- **Remote control...** (top left), or `python radio_gui.py --remote [CALLID]` (`remote-gui.bat`) with no station on this PC: the station window for a station running elsewhere, terminal or GUI, over Reticulum. Same display (spectrum, waveform, meters, click on the bar to jump; **MONITOR** in it calls the station like a player to hear what goes on air, Steady packets, about 28 kbit/s like a listener, not on LoRa; right click: output device and its volume), the buttons, volume, limiter and normalize, Listeners with Kick and Ban, **RRC Chat** (the same tab as the station: room settings, the room, write in it as the station; its data travels only while the tab is open), **Input** (stream address, a folder the station used before, input device, folder options, Switch now), **Playlist** (the station list with play now, queue, move and drag, remove, sort, search; tracks are added on the station; the list travels compressed only when it changes, about 22 KB for 1000 tracks), **Settings** (name, slots, transmission name, quality, announces, monitor, LXMF; the identity is only shown, export, import and new stay on the station), **Replies**, **NomadNet** (page settings and Preview; Edit page by hand and the file path stay on the station), **Stats**, **MASTER OUT** (the same tab as the station, it scrolls when the window is low), the station Log, and a **Console** for every `--ctl` command but the terminal-only ones (shutdown, identity, paths, admin), with the same **Commands** list as the player Admin row. **FOLDER** puts on air one of the folders the station used before (`folders`), never a path typed from afar. The buttons name the station they act on (Stop station, Restart station, Shut down station); after a Restart the window says the station is restarting and reconnects by itself. **Shut down station** works only if the owner allowed it: `--ctl remote shutdown on` on the station, or the box in Settings of a GUI station; a station run by systemd with Restart=always comes back by itself. It uses the player identity: the station must list the player LXMF address as admin (shown at the top, `--ctl admin add HASH` or Set admin). Pick the station by its Call ID, the last ones are kept in `remote_settings.json`. Every 0.4 s, slower on LoRa.

![remote control playlist](screenshots/remote_playlist.png)

- **MON** on the display: hear what goes on air on this PC (choose the device in Settings > Monitor).
- Meters have a dB scale; the amber line is the limiter ceiling.

Player:
- Double click a station to listen. Click the ☆ at the start of a row (or right click > Add to favourites) to star a station: favourites stay at the top of the list. **Refresh** asks the stations for their state now. **Quality** is what the station streams (High = 60 ms packets, Steady = 120 ms); on the station you listen to, **Receiving** shows what you get (Opus profile, packet length) and **kbit/s** the rate, like the station Listeners tab. "Play last station at start" resumes on launch. **Next** and **Random** switch to another station on air (Next goes by name, never the one playing). **Mute** silences the audio and keeps the station connected. **Restart** closes the player and opens it again the same way it was started. Double click the volume slider for 0 dB (the mark under it). **Save station** puts the Call ID typed in the list without listening (a station seen on a map whose announce never reached you): its name and state are asked at once. **My stats** (today and all time, in `storage/my_stats.json`, never track titles): listening time, listens, longest listen, tracks heard (a count), stations listened and seen, audio dropouts, and the stations you listen to most. "Retry on hang up" (on by default, `--reconnect` in the terminal player) tries 3 times when the station closes the call (at once if it announces again), then shows it offline.
- Buffer: more seconds = fewer dropouts on slow paths. **DROPS** counts the times the buffer ran empty (network); **CARD** the times the sound card ran dry with audio still in the buffer (PC too busy). From 0.9 stations, a packet lost on the way (LoRa, a busy link) is filled by the Opus decoder, so the buffer keeps its size instead of shrinking; the Log counts them as lost packets filled.
- **Leveler** (next to buffer, on by default; `--leveler` in the terminal player): every station at about the same loudness (-16 LUFS, at most 12 dB up or down, slow, never into the peaks of the last seconds).
- Your name: sent to the station inside the call, shown in its listener list. Empty = `Radio-LXST Client #xxxx` (start of your identity hash).
- **RRC Chat**: when the station you listen to has a chat room, the tab shows "NAME chats in #room on the hub ..." with **Join**: press it to enter the room. The player never joins by itself, at start the chat is off (hub and room stay saved). **Chat on RRC** with a hub and a room of your choice works for any other room. **Nick**: empty = Your name. Who is in the room and how many are on the right, write below and press Enter (`/` = hub command). **Text size** as in the station (11 by default). Same identity as the player, needs `cbor2`.
- **LXMF Commands**: pick a station and press help, info, status, link, subscribe or unsubscribe; the replies show below. They go over LXMF from the player identity (its LXMF address is at the bottom of the window, click to copy: the one a station adds with Set admin) to the station's LXMF address, shown in the list. On-air messages reach the player while it is open: they show in the status bar and the Log for a while, and in LXMF Commands. The tab and the Sub column of Stations show if you are subscribed. **Clear** empties only the replies shown, the subscription stays (`storage/subscriptions.json`). The first start makes the announce stamp of the player's LXMF address in the background (STAMP on the display, a few minutes, once): the command buttons are grey until then. **Announce** (next to Clear) sends the player's LXMF announce, so stations learn its key: once every 10 minutes at most. **Admin**: a station that adds your player address with Set admin tells it so, and an Admin row shows at the bottom for that station: type a command or pick one with **Commands** (the list covers the replies, Esc closes it; a word in capitals, like TEXT or TRACK, is selected to type over), then Enter or Send.

![player LXMF commands](screenshots/player_commands.png)

- If the first path is stale the player drops it and asks for a fresh one, then gives up. If the station is lost while playing (no audio for 20 s) it redials after 15, 30, 60 and 120 s; a station that stops on purpose is not redialed.

Line input, for example from an SDR program:
- Send the SDR audio to **CABLE Input** (VB-Audio Virtual Cable) and choose **CABLE Output**, or
- leave it on the speakers and choose **Loopback: <your speakers>**: everything the PC plays goes on air.
- On Linux the PulseAudio/PipeWire monitor sources work as loopback.

Both windows check GitHub at start and every 12 hours: when a newer version is out, a bar above the status line says so, click it to open the repo. Nothing is installed by itself. The version is in the window title, and the About tab shows it with the repo link and a fresh update check. If the shared Reticulum instance (rnsd or the app running it) goes away, a red bar says so (green for 5 s when it is back) and the station badge blinks WAITING; the station stays on air and is back on the network as soon as the instance returns. Loss and return are written in the log, terminal versions too. The terminal server and player write the same notice in their log.

Addresses are copied with a click: the CALL ID line on the display, the addresses in Settings, right click on a station or a listener.

## Listening with Sideband, Columba or rnphone

- **Sideband**: Voice, enter the Call ID, call. Use profile **SHQ** and **half duplex**. To see the station name instead of an anonymous caller, save its LXMF address as a contact.
- **Columba**: Chats > Voice > New call > Find by identity hash, paste the Call ID, Derive & look up (Search Network if it is not found), Start call. Profile MQ, HQ or SHQ.
- **rnphone** (`pip install lxst`): type the Call ID and press Enter; Enter again hangs up.
- Columba: not the low bandwidth profiles (ULBW, VLBW, LBW), it expects Codec2 there and the station sends Opus only.

## Messaging the station

With LXMF on, the station answers messages sent to its LXMF address:

- `help`, `info`, `status` (on air, listeners, now playing, short stats: `{stats}` in the reply), `link` (Call ID, all the station addresses, link to this repo)
- `subscribe`: a message each time the station goes on air, with the track or "Live Stream", and when it is stopped
- `unsubscribe`
- anything else: a hello with the list of commands

The player sends them from its **LXMF Commands** tab, rBrowser from the Commands pane of its Radio tab.

If the station has not heard the sender's announce yet, it asks the network for the sender's key first and then answers.

At most 20 answers per sender per minute, one on-air message every 30 min at most. Messages, subscriptions and deliveries show up in the station log. Subscribers are kept in `storage/subscribers.json`.

**Admin by LXMF**: add your LXMF address with **Set admin** (next to Announce now) or `--ctl set-admin HASH`, then send the `--ctl` commands as messages (`help` lists the sections, `help master` sends one: the whole list is more than a message). Not by message: `shutdown`, `save`, `add`, `import`, `unadd`, `identity`, `source folder` with a path (`source folder N` from `folders` is fine), `lxmf off`, adding or removing admins. `admin` lists them, `admin remove HASH` takes one off. Kept in `storage/admins.json`. Off for everyone: Settings > LXMF or `lxmf admin off`. The admin gets a message when added or removed. Also by message: `restart` (no new announce, you get a message when it is back), `kick N` / `ban N` (N from `listeners`; `banned`, `unban CALLID`, kept in `storage/banned.json`), `version`.

## Audio quality

- **Station**: **High** (default) sends 60 ms packets, up to 56 kbit/s per listener. **Steady** sends 120 ms packets, about 28 kbit/s, steadier on slow paths. Both are meant for internet links (TCP, I2P), not LoRa. It changes live (`quality steady|high` in the terminal): no Stop, listeners stay connected.
- **Player**: AUDIO QUALITY is the Opus profile: SHQ and HQ stereo 48 kHz, MQ stereo 24 kHz, LBW, VLBW and ULBW mono for low bandwidth. **STEADY** is SHQ in 120 ms packets, asked to the station even when it sends High: you get Steady, the other listeners keep High. It changes during the call; **Receiving** shows what you get. Stations before 0.8 ignore it.
- **Phones** (Sideband, rnphone, Columba) always get 60 ms packets (`--phone-any` or `phone60 off` sends them Steady too).
- One station is enough: no need for a High and a Steady copy of the same radio, which doubles the announces on the network.

## How it works

- The station announces up to three destinations from one identity, 5 s apart: `lxst.telephony` (the number to call), `radiolxst.station` (only name, version and quality: it says the station exists) and, with LXMF on, `lxmf.delivery` (its name in Sideband, messages) every few hours only.
- ffmpeg decodes stream and files, the sound card input is read directly; radio-lxst encodes Opus once per quality in use and sends the same frames to every listener on that quality.
- Announces never carry what changes. The players ask each station for its state (on air, listeners, track or "Live streaming", slots) with a `status` request over a Link: every 3 min per station heard in the last day, one at a time, and with **Refresh**; a station that does not reply is asked less and less often (6, 12, 24, 48 min, then every hour: each try may send a path request across the network) until it answers or announces again; the station playing tells it inside the call instead. A station that does not answer shows "no reply". The station answers 120 status requests a minute at most. Stations before 0.4 still put their state in the announce and are read from there.
- With RNS 1.6.1 or newer every announce carries a stamp. On the first start of a new station they take a few minutes (the display shows STAMPS n/2 or n/3), the station goes on air by itself when they are ready; later starts reuse them from disk.
- Stamps are random work: the time changes a lot from one to the next, even on the same machine. On Linux RNS uses all cores at low priority while making them, on Windows and macOS one core. To keep a small board free, limit the cores in `~/.reticulum/config` (slower stamps, same result), then restart:

  ```
  [stamps]
    max_workers = 1
  ```
- During the call the station also sends name, listeners and track in a msgpack key (`"radiolxst"`). LXST only reads the signalling and audio keys, so other phones ignore it.
- The caller's microphone is ignored.

## Changes

- 0.9: Needs RNS 1.6.2.
- 0.9: Added theme editor.
- 0.9: Copy and Paste themes as text.
- 0.9: Window size and place remembered.
- 0.9: Waveforms cached, lighter restart.
- 0.9: Added scheduled shows.
- 0.9: Added Hide titles.
- 0.9: Added player Leveler.
- 0.9: Lost packets filled, steady buffer.
- 0.9: Chat room in the link reply.
- 0.9: Added Android player APK.
- 0.9: Fixed choppy audio on slow devices.
- 0.9: Fixed player start with window off screen.
- 0.9: Fixed big cut text on high DPI screens.
- 0.9: Switch now always visible in the remote.
- 0.9: Added UI size.
- 0.9: Fixed restart while preparing stamps.
- 0.9: Added + Jingle in the playlist.
- 0.9: Jingles are draggable playlist tracks.
- 0.9: Added timed jingles on streams.
- 0.9: Wide Track column in the playlist.
- 0.9: Full title on hover in the playlist.
- 0.9: Fixed tracks moved by column drag.
- 0.9: Added lyrics in the player.
- 0.9: Lyrics translation under each line.
- 0.9: Lyrics in display and window.

<details><summary>0.8</summary>

- 0.8: Added admin commands by LXMF.
- 0.8: Output tab is now Settings.
- 0.8: Client Admin row for your stations.
- 0.8: Added themes.
- 0.8: VU meter with peak line.
- 0.8: Client changes theme without restart.
- 0.8: Added Restart to the station.
- 0.8: Restart keeps the track on air.
- 0.8: Client can ask for Steady.
- 0.8: Client shows its LXMF address.
- 0.8: Station changes theme without restart.
- 0.8: Admin commands in a list.
- 0.8: Fixed crashes from audio device names.
- 0.8: Added restart, kick, ban, version commands.
- 0.8: Announce every 120 min by default.
- 0.8: Added station NomadNet page.
- 0.8: Kick and ban from the Listeners menu.
- 0.8: Listeners show the client version.
- 0.8: Added Transmission name.
- 0.8: Added playlist search.
- 0.8: Long track names scroll.
- 0.8: Fixed Restart on big playlists.
- 0.8: Playlist counts tracks and folders.
- 0.8: Added + Playlist (m3u, pls, xspf, wpl, asx).
- 0.8: Page stamp no longer stalls the audio.
- 0.8: Page visits today and total.
- 0.8: Most played optional on the page.
- 0.8: Added Clear most played.
- 0.8: Page node announces every 360 min.
- 0.8: Page centres only header and footer.
- 0.8: Page lists connected hosts.
- 0.8: Fixed listener selection lost.
- 0.8: Added RRC chat room.
- 0.8: Page shows the RRC chat.
- 0.8: Page links to itself.
- 0.8: Faster chat settings.
- 0.8: Chat text size.
- 0.8: Restart and off air notices.
- 0.8: Added spectrum analyser.
- 0.8: Added track waveform.
- 0.8: Theme styles for the progress bar.
- 0.8: Theme effects on the display.
- 0.8: Added audiocheck command.
- 0.8: OUT level in real LUFS.
- 0.8: Finer and taller VU meter.
- 0.8: Units on the display.
- 0.8: Spectrum frequencies and limiter strip.
- 0.8: Limiter shown on the waveform.
- 0.8: Taller progress bar.
- 0.8: Fixed display overlap on Linux.
- 0.8: OUT level also in dB RMS.
- 0.8: OUT peak in dBFS.
- 0.8: Spectrum up to 22 kHz.
- 0.8: Spectrum shows soft highs.
- 0.8: Taller spectrum with dB scale.
- 0.8: Spectrum peak caps and limiter line.
- 0.8: Taller waveform.
- 0.8: Same display layout in every theme.
- 0.8: Client window is now RADIO-LXST PLAYER.
- 0.8: Terminal player shows OUT LUFS and peak.
- 0.8: List columns keep their width.
- 0.8: Columns fit their content.
- 0.8: Stations in a fixed order.
- 0.8: Scrollbar on long lists.
- 0.8: Forget stations off air.
- 0.8: Player keeps its window size.
- 0.8: Player errors go to the Log.
- 0.8: Section lines on the display.
- 0.8: Track row with show name.
- 0.8: Full width bar, times under it.
- 0.8: Wider station volume slider.
- 0.8: RRC keepalive, drop reason in the Log.
- 0.8: Chat users list and count.
- 0.8: Chat readable in every theme.
- 0.8: Fixed chat not scrolling down.
- 0.8: Player joins the station chat.
- 0.8: Room !commands, RRC replies editable.
- 0.8: Added MASTER OUT tab.
- 0.8: Master presets and Master DSP button.
- 0.8: Next track now on the station bar.
- 0.8: Fixed player chat text size.
- 0.8: Link and info show the NomadNet page.
- 0.8: More room commands, top listeners.
- 0.8: Top listeners in the Stats tab.
- 0.8: Save and forget hubs from --ctl.
- 0.8: Scrollbars follow the theme.
- 0.8: Fixed accents in stream titles.
- 0.8: Station shows LXMF, NomadNet, RRC state.
- 0.8: New button icons.
- 0.8: Identity export, import, new (also --ctl).
- 0.8: First stamps no longer freeze the GUI.
- 0.8: Remote control of a station.
- 0.8: Folders and shut down from the remote.
- 0.8: Clearer remote control buttons.
- 0.8: RRC Chat tab in the remote.
- 0.8: Input tab in the remote.
- 0.8: Playlist tab in the remote.
- 0.8: Settings tab in the remote.
- 0.8: Replies, NomadNet, Stats, MASTER OUT in the remote.
- 0.8: Help by LXMF in sections (help master...).
- 0.8: Every command in the Commands list.
- 0.8: Added Jingles every N tracks.
- 0.8: MONITOR in the remote control.
- 0.8: Admins marked in Listeners.
- 0.8: confirm on|off from --ctl.
- 0.8: Apostrophes in name, show, chat say and topic.

</details>

<details><summary>0.7</summary>

- 0.7: Added terminal station control.
- 0.7: Terminal station starts without a source.
- 0.7: Fixed silent audio in Columba.
- 0.7: High quality by default.
- 0.7: Added Clear to Playlist.
- 0.7: Client shows stream quality.
- 0.7: Quality changes live.
- 0.7: Fixed clicks on busy PCs.
- 0.7: Lighter Playlist while measuring BPM.
- 0.7: Artist from file tags when missing.
- 0.7: Station shows OUT level.
- 0.7: Client shows CPU and RAM.
- 0.7: Playlist keeps its scroll on Remove.
- 0.7: Fixed ffmpeg not found as Linux service.
- 0.7: Client counts all sound card gaps.
- 0.7: Fixed jumps after long listening.
- 0.7: Fixed crash on quick Stop/Play or MON.
- 0.7: Fixed choppy audio on Windows.
- 0.7: Client quality changes while listening.
- 0.7: Added station Stats.
- 0.7: Added playlist Gain column.
- 0.7: Added app icons.
- 0.7: Added Restart and Save to the client.
- 0.7: Client shows OUT level.
- 0.7: Fixed gaps while the client works.
- 0.7: Fewer requests to silent stations.
- 0.7: Client shows station version.
- 0.7: Added My stats to the client.
- 0.7: Added Next and Random to the client.
- 0.7: Longer volume slider, double click = 0 dB.
- 0.7: Fixed stamp work left running on close.
- 0.7: Fixed missing button icons on Linux.
- 0.7: Fixed empty station version while listening.
- 0.7: Added favourite stations.

</details>

<details><summary>0.6</summary>

- 0.6: Folder reads subfolders.
- 0.6: Added fade, crossfade, gap removal.
- 0.6: Added track progress bar.
- 0.6: Scrolling live text for streams.
- 0.6: Shows the stream track title.
- 0.6: Crossfade on source switch.
- 0.6: Added Playlist tab.
- 0.6: Added played marks.
- 0.6: Added BPM detection.
- 0.6: More playlist sort options.
- 0.6: Added play counts and lengths.
- 0.6: Play now starts the station.
- 0.6: Optional confirm before track change.
- 0.6: Shows CPU and RAM use.
- 0.6: Added Beatmix (experimental).
- 0.6: Shows track time left.
- 0.6: Bar blinks during mixes.
- 0.6: Mixing tracks amber in Playlist.
- 0.6: Added Beatmix log.
- 0.6: Added Normalize.
- 0.6: Fixed clipping in mixes.
- 0.6: Beatmix aligns kicks better.
- 0.6: Track on air in bold.
- 0.6: Add files and folders to Playlist.
- 0.6: Terminal reads GUI settings.
- 0.6: One station per identity.
- 0.6: Fixed gap at track change.
- 0.6: Fixed jump at track change.
- 0.6: Beatmix test-renders each mix.
- 0.6: Added Beatmix loop out/in.
- 0.6: Beatmix kicks closer together.
- 0.6: Fixed beatmix of same-BPM tracks.
- 0.6: Fixed mono/surround output in client.
- 0.6: Stop asks before going off air.
- 0.6: Client sees stations back on air.
- 0.6: Added Retry on hang up.
- 0.6: Added Mute to the client.
- 0.6: Fixed client giving up after one retry.
- 0.6: Fixed shaking window on long titles.
- 0.6: Click the bar to seek.
- 0.6: Beatmix follows tempo changes in DJ sets.
- 0.6: Beatmix not fooled by off-beat bass.
- 0.6: Smoother beatmix fades.

</details>

<details><summary>0.5</summary>

- 0.5: Added update check on GitHub.
- 0.5: Added About tab and version in title.
- 0.5: Shows lost RNS shared instance.
- 0.5: One client at a time.
- 0.5: Station answers unknown senders.
- 0.5: Fixed right click menu on Linux (thanks ant9000).
- 0.5: Client log shows the LXMF address.
- 0.5: Added client Announce button.
- 0.5: Clear keeps subscriptions.

</details>

<details><summary>0.4</summary>

- 0.4: Added LXMF autoresponder.
- 0.4: Added subscribe for on-air messages.
- 0.4: Listener names in the list.
- 0.4: Announces 5 s apart.
- 0.4: LXMF announce every 3 h.
- 0.4: Added listener slots.
- 0.4: Stopped stations shown offline.
- 0.4: Ignore replayed station announces.
- 0.4: Client sends its name in the call.
- 0.4: 20 LXMF replies per minute.
- 0.4: Added client Commands tab.
- 0.4: Added custom station replies.
- 0.4: link sends all addresses and repo.
- 0.4: Client shows subscriptions.
- 0.4: Held announces sent after the gap.
- 0.4: Station state by request, not in announces.

</details>

<details><summary>0.3</summary>

- 0.3: Added MON local monitor.
- 0.3: Added dB scale and ceiling line on meters.
- 0.3: Added stamp preparation before going on air.
- 0.3: Announce every 60 min by default.
- 0.3: Announce limits: periodic 20 min min, any 10 min min.
- 0.3: Client buffer 3 s by default.
- 0.3: Client retries a stale path.
- 0.3: Client redials after a drop.
- 0.3: Fixed audio crashes on Windows.
- 0.3: Fixed crash when switching stations.
- 0.3: "Live streaming" for streams and line input.
- 0.3: Client log file in storage.

</details>

<details><summary>0.2</summary>

- 0.2: Added line input source (mic, sound card, VB-Cable, loopback).

</details>

<details><summary>0.1</summary>

- 0.1: First release.

</details>

## Files

`radio_lxst.py` station engine and terminal station, `station_lxmf.py` station messages, `radio_gui.py` station window, `station_ctl.py` terminal control and commands, `station_stats.py` statistics, `station_page.py` NomadNet page, `station_rrc.py` station RRC chat, `station_remote.py` remote control server, `remote_gui.py` remote control window, `master.py` and `master_tab.py` MASTER OUT, `radio_client.py` player engine and terminal player, `client_lxmf.py` player commands, `radio_client_gui.py` player window, `player_rrc.py` player RRC chat, `listener_stats.py` player My stats, `lyrics.py` and `lyrics_gui.py` player lyrics, `ui_common.py` shared look, `update_check.py` new version check, `bpm.py` BPM detection, `rns_watch.py` shared instance watch, `icons/` window icons, `docs/` install guides.

Settings are saved next to the scripts (`settings.json`, `client_settings.json`), identities and the station list in `storage/`. The player GUI also writes `storage/client.log` (and `client_crash.log` if it ever crashes). Run one server per identity. Only one player at a time can use the same `storage/` folder: a second one (window or terminal) says so and does not start.

## Responsible use

Whoever runs a station is solely responsible for what it broadcasts and must hold the rights to it. The author strongly discourages music piracy: broadcast only your own works, free-licensed music, or content you are allowed to share.

## License

Released under the **Reticulum License**, the same license as [Reticulum](https://github.com/markqvist/Reticulum): free to use, modify and share, but not in systems meant to harm people and not for AI/ML training datasets or models. Full text in [LICENSE](LICENSE).
