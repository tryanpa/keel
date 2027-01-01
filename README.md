# Keel

A classroom procedure system for one room. Students scan their ID at the door to check in, and scan (or tap their name) to
use the hall pass. The teacher sees who is here, who is late, who is missing and who is out on one page.

It merges two earlier projects: **Desoto** (the hall pass tracker, which is the base) and **CATSv3** (barcode attendance).
"Keel" is a working name. See [Renaming](#renaming).

| Procedure | What it does |
|---|---|
| **Attendance** | The first scan in a class checks the student in as on time, tardy or tardy-absent, using your bell schedule |
| **Hall pass** | A line for one pass, a countdown on a hallway display, an optional physical pass with a sensor, and an optional pass bank |

Either one can be turned off in **Settings → Procedures**. That hides it and keeps its records.

## Run

    ./start.sh

That sets up the virtualenv and dependencies the first time, then starts the server and prints the
kiosk, display and admin addresses. To change settings, copy `.env.example` to `.env` and edit it
(for example `PORT=8080`). Manual equivalent:

    pip install -r requirements.txt
    uvicorn classroom.app:app --host 0.0.0.0 --port 8000

**Trying it after school:** `venv/bin/python tools/practice.py` (Windows: `venv\Scripts\python tools\practice.py`) runs a practice
school day that starts now, on http://localhost:8001/admin.html. Classes last 12 minutes, and made-up students scan in, take the pass and
come back. It starts with nine made-up weeks of history, so there are streaks and badges to see. The admin password there is `practice day`. It keeps its own data, so your real students and records aren't touched. Add `--no-students` to do the scanning yourself.

| Page | URL |
|---|---|
| Kiosk (simulator buttons appear when the simulator is on) | `http://<host>:8000/` |
| Hallway display | `http://<host>:8000/display.html` |
| Classboard | `http://<host>:8000/classboard.html` |
| Admin | `http://<host>:8000/admin.html` (CATSv3's `/dashboard` and `/admin` lead here too) |

## Admin password

The admin pages show student records, so they always need a password. The kiosk, hallway display and Classboard don't.

- **First time:** open the Admin page **on the computer that runs the server** (`http://localhost:8000/admin.html`) and choose one. Other
  computers can't create the first password, so nobody else on the network can claim it. The Pi installer asks for it instead.
- **Updating from a version with a PIN:** the Admin page asks for your PIN one last time, from any computer, and then has you choose a password.
  After that the PIN does nothing, and you can delete the `CLASSROOM_ADMIN_PIN` line from `.env`.
- **Rules:** at least 10 characters and not just numbers. A few unrelated words work well.
- **Staying signed in:** 12 hours, or until you press **Sign out**, close the browser or the server restarts. Ten wrong tries from one
  computer make that computer wait five minutes.
- **Change it:** **Settings → Admin Password**. Every other device is signed out.
- **Forgot it:** on the computer that runs the server, run `venv/bin/python tools/set_password.py` (Windows: `venv\Scripts\python tools\set_password.py`).

Only a salted hash is saved, in `data/password.json`. The pages use plain `http`, so the password isn't encrypted on its way across the
network. Don't reuse one from your other accounts.

## Student IDs and privacy

Attendance follows the same rules. Rosters carry a student ID, but IDs are **never** sent to the kiosk or the hallway display; only
the password-protected admin endpoints return them. In the admin pages IDs are masked
(`••••567`) until you tick **Show student IDs**. Real student data lives in `data/` (git-ignored):
`roster.json`, `schedules.json`, `settings.json`, `password.json`, `kiosks.json` and `records.db` (check-ins, pass trips, pass bank and detentions). Don't commit that folder.

### Student names and paired kiosks

- **Scanning ID cards (the default):** the class lists are never sent to the kiosk or the hallway display. There is nothing to set up.
- **Tapping names:** off until you turn it on in **Settings → Student Interaction**. The kiosk then has to show the names, so Keel sends them
  only to kiosks you have paired. Any other device that opens the kiosk page sees a request for a code, and no names.
- **To pair a kiosk:** press **Pair a kiosk** in that section and enter the six digits on the kiosk. A code pairs one kiosk, lasts five
  minutes, and is thrown away after 20 wrong tries. The kiosk stays paired until you press **Unpair** there or its browser data is cleared.
- **A kiosk on the computer that runs the server** needs no pairing when it opens the page as `http://localhost:8000/`, which is what the Pi
  installer sets up.
- **Still sent to every screen:** the names of students who are out or in line, because the kiosk and hallway display show them.

Pairing doesn't stop a student at the kiosk from reading classmates' names or tapping someone else's, so scanning is the better choice where you
have a scanner. The pages use plain `http`, so names on their way to a paired kiosk could still be read by someone monitoring the network.
Paired kiosks are listed in `data/kiosks.json`, with only a hash of each one's key.

## Set up your room

1. **Bell Schedules** in the admin site: replace the sample times with yours. Attendance and the pass hours both depend on this.
2. **Roster**: import your CSV. A student in two of your classes is listed once for each.
3. **Settings**: choose which procedures are on, the tardy rules, the class goal, and the theme (Standard, Memphis, Magenta or Synthwave).
4. Check the computer's clock and time zone. A Pi that is unplugged with no internet or clock battery loses the time.

### On a network with no internet

The kiosk, hallway display and admin pages load everything from the server, fonts included, so they work on an isolated network. Two things still need care:

- **Installing and updating** need the internet. Set the computer up first, then move it to the isolated network.
- **The clock:** computers normally set their clock from the internet. Without it a Pi has the wrong time after losing power, and
  attendance follows the clock. Give the Pi a clock battery (the Pi 5 has a connector for one; older models need an add-on clock board).

## Attendance

| Status | Meaning |
|---|---|
| **On time** | Scanned from the start of passing time through 2 minutes after the bell |
| **Tardy** | After that, before half the class has passed |
| **Tardy-absent** | After half the class has passed |
| **Absent** | No scan. Shown as "Not yet" until the on-time minutes are over |

Both numbers are settings. This is a memory aid for taking the official roll, not a replacement for it.

- **What a scan means:** the first scan in a class checks the student in. Later scans in that class ask for the hall pass, or return it.
  A second scan within 10 seconds is treated as the same card read twice. In tap-a-name mode, scans only check students in.
- **Wrong class:** a student whose class isn't meeting is told so, and nothing is recorded. When no class is meeting, a scan only works the pass.
- **Attendance** page: any day, by period. Change a student's status with **Mark…**, or export the day to CSV.
- **Attendance Data**: percent on time by day, and on-time, late and absent counts per student. A class where nobody checked in
  (a holiday, or a period that didn't meet) isn't counted. Past days keep the roster they had, so a new roster doesn't change old absences.
- **Detention**: a list of detentions owed and served. Off until you turn it on in Settings.

### Bell schedules

Each schedule has its class times, the weekdays it runs, and any special dates. A special date wins over the weekday. A weekday or
date can only follow one schedule. A day with no schedule has no classes.

### When passes are open

Passes are closed for the first and last 10 minutes of each class, and during passing time. Both numbers are settings; 0 turns that end off.
When passes close, the line is cleared. A student who is out can always come back, and **Start trip now** on the Live page always works.
Outside class hours passes are open.

## Streaks and badges

Students who follow the routine are told so, every time. On by default; **Settings → Streaks and Badges** turns it off.

| | Attendance | Hall pass |
|---|---|---|
| **Adds a day** | On time | Back within the pass length |
| **Ends the streak** | Tardy or tardy-absent | Back late |
| **Does neither** | Absent | Up to 30 seconds late, marked returned by the teacher, or no return logged |

- **At most one a day in each class** counts, so taking extra passes earns nothing. Each class has its own streak.
- **Absences don't end a streak**, because Keel can't tell an excused absence from the others.
- **Badges:** 5, 10 and 25 days on time in a row; 50 and 100 days on time altogether; back on time 3 and 10 pass days in a row.
  They are listed at the top of `classroom/acknowledge.py`.
- **At the kiosk** an on-time check-in or return shows the streak. A new badge gets its own popup with confetti, which
  the next scan clears, so it never holds up the line. **My streaks and badges**, then a scan, shows a
  student their own card. That scan doesn't check them in or use the pass. A streak that ends is never mentioned.
- **For the teacher:** the **Streaks & Badges** page lists every student, and **Worth a mention** lists badges from the last 7 days until you
  mark them mentioned. The bottom bar can show that list too.
- **On the hallway display:** only the class as a whole, such as "Period 3: 96% on time this week", with a goal you set (90% to start, 0 hides
  it). Absences aren't counted. No student's streak or badge ever appears there.

Streaks and badges are worked out from the check-ins and the pass log, so past records count and correcting a record corrects the streak.

## Moving from CATSv3 or Desoto

**CATSv3:** stop the server, then run this. It brings over the roster, bell schedules, past scans and detentions, and only reads the old folder.

    venv/bin/python tools/import_catsv3.py ~/cats_v3

It lists anything to check, such as two schedules that claim the same date. The separate `scanner.py` program is no longer needed: the
kiosk page reads the scanner. **Turn the old service off**, because it holds the scanner so nothing else can read it:
`sudo systemctl disable --now cats-scanner cats-app cage-kiosk`.

**Desoto:** copy the contents of its `data/` folder into this one's `data/` before the first start. Your roster, settings and pass bank carry over,
and `trips.db` is copied into `records.db`. In `.env`, change `DESOTO_` to `CLASSROOM_` at the start of each name. On a Pi, turn the
old service off with `sudo systemctl disable --now desoto`, and take the `desoto-kiosk` line out of `~/.config/labwc/autostart`.

**Left behind on purpose:** the Synthwave theme, the kiosk page's ID display (IDs never appear on student screens now), and one-file-per-day storage.

## Admin

The menu has four groups: **Current** (Live), **Records** (Attendance, Streaks & Badges, Detention, Pass Log), **Analytics** (Attendance Data,
Pass Data) and **Setup** (Roster, Bell Schedules, Pass Bank, Settings).

- **Live** follows the class. While you take roll it shows who isn't here yet; once passes open it shows who is out and who is waiting;
  when passes close it shows whether everyone is back. The **Pass Buffer** and your bell schedule decide the times. With no buffer at the
  start it opens on attendance for 5 minutes, and with none at the end there is no closing part. Click a part of the class to look at it early.
  The page also has the red **Suspend all passes** switch (see below), **Clear queue**, **Mark returned** if the sensor missed a return,
  and **Add a student** for a forgotten card.
- **Bottom bar**, on every admin page: takes turns showing the views you choose in **Settings → Bottom Bar**: the date and time left,
  attendance, today's classes, the hall pass, and badges worth a mention. It waits while the mouse is over it. Attendance is skipped at the start and end of class, when Live already shows it.
- **Roster**: import from CSV, add or remove a student. The roster is stored as JSON.
- **Pass Bank**: pass limits, late penalties, holds and grading periods (off until you turn it on).
- **Pass Log**: every trip with student, period, ID, out time, in time, date, length and result
  (on time / over time). Filter by date, period or search; export to CSV.
- **Pass Data**: totals, average / longest trip, over-time counts, trips per day, average length by day,
  time-of-day and per-period charts, and a sortable per-student table with a 12-week trend.
  Every chart has a **Table** view. Export per-student numbers to CSV.
- **Settings**: one line per section, showing its current choice; click to open it. **Procedures** (attendance and hall pass, on or off),
  **Attendance Rules**, **Streaks and Badges**, **Student Interaction** (scan ID cards or tap names, and paired kiosks), **Pass Buffer** (when passes are closed), **Pass Length**, **Bottom Bar**, **Theme**,
  **Countdown Style**, **Sensor and Testing** (sensor or simulator, test controls, sensor test) and **This Computer** (shut down / restart). Applied live.
  Simulator on = the kiosk shows Take pass / Return pass buttons and the real sensor is ignored; off = the
  sensor controls the pass and the buttons disappear. Switching back to Sensor catches up with where the pass
  really is. A computer with no sensor configured can't turn the simulator off. When `CLASSROOM_GPIO_PIN` is set,
  a fresh install starts on Sensor; otherwise it starts on Simulator. Both only matter while students tap names. The page header shows "· Simulator" while it is on.

### Roster CSV

A header row, then one student per row. Columns can be in any order and are matched by name:

| Meaning | Accepted headers |
|---|---|
| Name | `Name`, `Student Name`, `Full Name` **or** `First` + `Last` |
| ID | `ID`, `Student ID`, `Student Number`, `Barcode` |
| Period | `Period`, `Class Period`, `Pd`, `Hour` (values like `3`, `P3`, `Period 3`) |

`Last, First` names become `First Last`. If the file has no Period column, enter a period for the
whole file. Importing shows a preview (new / removed counts and any warnings) before anything changes.
**Replace roster** swaps the whole roster; **Add & update** only adds or updates (matched by period + ID).
Two students with the same name in one period are listed as `Name` and `Name (2)`.

## Config (environment variables)

| Variable | Meaning |
|---|---|
| `CLASSROOM_APP_NAME` | the name shown on every page (default Keel) |
| `CLASSROOM_ADMIN_PIN` | the PIN of an older version, asked for once when you create the [admin password](#admin-password) |
| `CLASSROOM_DATA` | data folder (default `./data`) |
| `CLASSROOM_ROSTER` | roster file (default `<data>/roster.json`, seeded from `roster.sample.json`) |
| `CLASSROOM_SECONDS` | starting trip length in seconds (default 420). A length chosen in admin Settings overrides it |
| `CLASSROOM_GPIO_PIN` | BCM pin of the hall sensor (Raspberry Pi) |

## Hall pass by ID card

Students scan their ID card for the pass unless you choose **Tap names** in **Settings → Student Interaction** (see [paired kiosks](#student-names-and-paired-kiosks)).
No sensor or physical pass is used in this mode (the Pass input card is dimmed).

How a trip goes:

1. A student scans their card. If the pass is free and nobody is waiting, their trip **starts at once**. Otherwise they
   are **added to the line** and the kiosk says "you are #3 in line".
2. When the pass is free, the first student in line is **called**: the hallway display shows "Your turn: scan your ID to
   start" with a countdown. They scan again to check in and the timer starts. Nobody can jump the line.
3. If they don't scan in time (default 1 minute, set in Settings), they are skipped and can scan to rejoin at the back.
4. A scan when they are back **ends the trip**. A trip that never gets a return scan is closed after 10 min to 1 hour
   (default 30) and kept in the log as "No return logged", so a forgotten scan can't block the pass.

Safeguards: unrecognised IDs just show "ID not recognized" (and after 20 in a minute scanning pauses, so nobody can
guess IDs); the tap endpoints are switched off in this mode; by default IDs typed by hand are refused (a scanner types a
whole ID in a fraction of a second); the ID is never displayed or sent to the kiosk or display. Each log row records how
the student identified: **Scan**, **Tap** or **Teacher**.

**Forgotten or lost card:** admin **Live → Add a student by name** adds them to the line or starts their trip, logged as
"Teacher". **Mark returned** ends a trip, and **Clear queue** / **Remove** work as before.

**Scanner:** the Transmonde 4010E is known to work. Any USB barcode/QR scanner that works like a keyboard (it types the ID, then Enter) works; use a 2D scanner
for QR codes. The kiosk only listens while it is the open window (the display and admin pages ignore them). It
accepts a scan that ends in Enter or Tab, or with no ending at all (a short pause means the scan is finished).
If a QR code holds more than the number (for example a web address), the server accepts it as long as it contains
exactly one known student ID. Keep the Pi's keyboard layout on US, since scanners send US key codes. To test with no scanner,
set **Settings → Sensor and Testing → Test controls** to **Show**: the kiosk footer then has a box where you can type an ID.

What scanning does and doesn't prove: it shows someone has the card, not that they are the student. Cards can be lent or a
barcode photographed, so it is better than tapping a name, not perfect. A student listed in more than one period is
treated as being in the class that is meeting now, or the first period listed when none is.

## Suspend all passes (the red switch)

Admin **Live** tab, at the top: **Suspend all passes** turns passes off for everyone until you press **Resume passes**. It is saved,
so it survives a restart. While it is on:

- Every scan or tap gets a red message: *"All passes have been suspended. Please see your teacher."* A scan of an unrecognised ID gets the
  same answer, so it can't be used to test IDs. The kiosk also shows a red strip, and the hallway display shows "Passes suspended".
- A student who is **already out can still return** (scan back in, or return the pass) so their trip can end.
- The line is **frozen**: nobody is skipped while suspended, and when you resume the next student gets a fresh time to scan.
- **Add a student by name → Start trip now** still works, so you can always override.
- In tap mode with the physical pass, the server can stop students joining the line but cannot physically lock the pass.
- It works whether or not the pass bank is on, and it needs the admin password like all admin changes.

## Pass bank (pass limits, late penalties, holds)

Admin **Pass Bank** page. It is **off by default**; nothing changes until you switch it on. It works the same for tapping
names and scanning IDs.

- **Every trip costs 1 pass** from the student's bank. Each student starts a refill period with the number you set
  (**Passes per student**). A student with no passes left, or **on hold**, can't join the line: the kiosk tells them to see you
  (in scan mode this is the "ID scanned" message; in tap mode a popup).
- **Late returns:** past the pass length plus a grace time (default 30 s) a return is late. The first late return in a refill
  period (**Free late warnings**, default 1) only shows a popup on the kiosk: *"Alex, you are 2:15 late. If you continue to go
  over, your pass bank will be debited."* Each late return after that also takes **Passes taken per late return** (default 1)
  from the bank, and the popup says so and how many are left. Passes never go below zero.
- **Kiosk only:** the late popup is delivered only to the kiosk, never the hallway display. It has no button and clears by itself after 5 seconds (a tap also closes it).
  A teacher's **Mark returned**, a closed runaway trip, and a trip with no student (pass taken without queuing) are never counted as late.
- **Refills:** add **grading periods** with start and end dates. Every bank refills (and late counts clear) automatically the day a
  new period begins. Passes don't carry over. Adding the period already in progress doesn't refill anyone; press
  **Refill all banks now** for that. Holds are kept through a refill.
- **Holds:** **Hold** takes a student's pass privilege away (optional private note) and removes them from the line; **Resume** gives it back.
- **Teacher tools:** −1, +1 and Set… per student, a **History** for every student (each trip, late return, adjustment, refill and hold with
  the reason and balance), filters for low / none left / on hold, and a CSV export. **Live → Add a student by name → Start trip now**
  works even at zero passes (it still uses a pass if any are left) so you can always override.
- **Banks follow the student ID** (or period + name when there is no ID), so they survive re-importing the roster.

## Classboard

`classboard.html` is for a TV or large panel the whole class can see. Open it on that screen and press F11 (full screen). It shows:

- **The time left in class** and the day's bell schedule. Only periods in the schedule appear, so lunch is an open space.
- **The hall pass**, with the same information as the hallway display, and the class goal.
- **Coming up:** calendar items typed under **Admin → Classboard**. Past ones drop off by themselves.
- **As you come in:** your entry steps. They replace the calendar from passing time until 5 minutes after the bell.
- **Announcements:** also typed there, each with an optional last day. Several take turns, 15 seconds each.

**Styles:** choose Classic, Mission control, Circuit board, Pixel blocks or Signal under **Admin → Classboard**. Magenta and Synthwave show all five in their own colors. Memphis always uses Classic.

A card with nothing in it is left out and the others widen. The page needs no password, so don't type anything about a student.
It does not sync with an outside calendar yet.

**Website posts (optional, off by default):** under **Admin → Classboard**, type your class website's address and turn on *Display posts from a website*.
Keel finds the site's feed (RSS or Atom; Blogger, WordPress and most others have one), reads it every 15 minutes and shows the newest 1 to 5 posts with your
announcements. Only text is shown. The computer that runs Keel needs internet access for this: a browser on another computer can't pass the posts along,
because websites don't let other pages read their feeds. If the connection drops, the last posts stay up.

## Raspberry Pi setup (kiosk + hallway display)

Tested only by dry run so far (`--dry-run` prints every step and changes nothing). Written for Raspberry Pi OS
**Trixie** (also fine on Bookworm), desktop edition, with the Pi set to your network and this repo cloned on it.

**Pi 1: server + touch kiosk** (the Pi that has the sensor and the touchscreen):

    git clone <your repo URL> keel && cd keel
    ./deploy/pi-install.sh --hostname classroom          # try it first with --dry-run
    sudo reboot

It installs the packages, builds the virtualenv (with the system GPIO libraries), asks for an admin password, runs the
server as a systemd service (`classroom`, starts at boot and restarts if it stops), and opens the kiosk full screen at
every login (desktop autologin on, screen blanking off). Use `--no-kiosk` for a server with no screen.
To run the screen without a desktop, see [Full screen with Cage](#full-screen-with-cage-no-desktop).
Check it: `systemctl status classroom`, logs: `journalctl -u classroom -f`.

**Pi 2: hallway display** (any Pi with a screen; no Python needed):

    git clone <your repo URL> keel && cd keel
    ./deploy/pi-install.sh display classroom.local       # or the server Pi's IP address
    sudo reboot

If `classroom.local` doesn't resolve (some school networks block it), use the server Pi's IP address instead, and give
that Pi a fixed address in your router. The browser waits for the server, so power-up order doesn't matter.

If the touch lands in the wrong place, or the screen still sleeps, check Raspberry Pi Configuration -> Display
(screen blanking) and the Screen Configuration tool (touch mapping); both are standard Trixie settings.

### Full screen with Cage (no desktop)

[Cage](https://github.com/cage-kiosk/cage) shows one program, full screen, and nothing else: no desktop, taskbar or pop-ups. The computer turns on and
goes straight to the Keel page. Use it **instead of** the desktop kiosk above, for any screen: the scanning kiosk, a hallway display, a Classboard
or a second kiosk. It works on Raspberry Pi OS **Lite** or desktop, and the steps are the same for a Debian 13 PC, except that the installer in step 2 is for a Pi only.

Do this while the computer has internet. Afterwards it can move to an isolated network.

**1. Get ready.** Cage leaves no place to log in on the screen itself, so turn on SSH first. Then you can always reach the computer from another one.

    sudo raspi-config nonint do_ssh 0        # Debian PC: sudo apt install openssh-server
    sudo apt update
    sudo apt install -y git curl cage chromium polkitd
    git clone <your repo URL> keel && cd keel

Don't skip `polkitd`. Without it Cage isn't allowed to use the screen and you get a black one.

**2. Only on the computer that runs Keel,** install the server without the desktop kiosk. Skip this on every other screen.

    ./deploy/pi-install.sh --no-kiosk --hostname classroom

It asks you to choose the admin password. Use the admin pages from another computer, since this one will only show the kiosk.

**3. Choose the page** this screen shows. Type one of these lines:

    PAGE=http://localhost:8000/                            # scanning kiosk, on the computer that runs Keel
    PAGE=http://localhost:8000/combo.html                  # the same, with the hallway display above it
    PAGE=http://classroom.local:8000/display.html          # hallway display on its own computer
    PAGE=http://classroom.local:8000/classboard.html       # Classboard on its own computer
    PAGE=http://classroom.local:8000/                      # a second kiosk

If `classroom.local` doesn't work on your network, use the Keel computer's IP address. A second kiosk that uses **Tap names** asks for a
[pairing code](#student-names-and-paired-kiosks) the first time, and remembers it after that.

**4. Create the service.** In the same window, still in the `keel` folder, paste this whole block. It fills in your user name, the folder and the page.

    sudo tee /etc/systemd/system/cage-kiosk.service >/dev/null <<UNIT
    [Unit]
    Description=Keel page, full screen in Cage
    After=systemd-user-sessions.service getty@tty1.service
    Conflicts=getty@tty1.service

    [Service]
    User=$(id -un)
    PAMName=login
    TTYPath=/dev/tty1
    StandardInput=tty
    StandardOutput=journal
    StandardError=journal
    UtmpIdentifier=tty1
    UtmpMode=user
    TTYReset=yes
    TTYVHangup=yes
    TTYVTDisallocate=yes
    Environment=XDG_SESSION_TYPE=wayland
    Environment=LIBSEAT_BACKEND=logind
    Environment=WLR_LIBINPUT_NO_DEVICES=1
    ExecStart=/usr/bin/cage -- $(pwd)/deploy/kiosk.sh $PAGE
    Restart=always
    RestartSec=3

    [Install]
    WantedBy=multi-user.target
    UNIT

`WLR_LIBINPUT_NO_DEVICES=1` lets a display start with no keyboard, mouse or touchscreen attached. `deploy/kiosk.sh` waits for Keel to answer, so the
computers can be turned on in any order, and reopens the browser if it closes.

**5. Turn it on and restart.** The `set-default` line stops the desktop from starting, if there is one.

    grep ExecStart /etc/systemd/system/cage-kiosk.service      # should end with your page
    sudo systemctl daemon-reload
    sudo systemctl enable cage-kiosk
    sudo systemctl set-default multi-user.target
    sudo reboot

**Later on** (over SSH):

| To… | Run |
|---|---|
| Show a different page | `sudo systemctl edit --full cage-kiosk`, change the address on the `ExecStart` line, then `sudo systemctl restart cage-kiosk` |
| Reload the screen | `sudo systemctl restart cage-kiosk` |
| See what went wrong | `journalctl -u cage-kiosk -b` |
| Go back to the desktop | `sudo systemctl disable cage-kiosk`, `sudo systemctl set-default graphical.target`, then `sudo reboot` |

**If something looks wrong:**

- **The screen stays black:** the page probably isn't answering yet. Try `curl -I` with the page's address. If it answers, look at the log: "Could not activate session" means `polkitd` is missing.
- **A mouse pointer sits in the middle of the screen:** unplug the mouse. Cage hides the pointer when there isn't one. Some wireless keyboards and scanners count as a mouse too.
- **Scans do nothing:** the scanner has to be plugged into the computer showing the kiosk page. If you moved from CATSv3, turn its old services off ([how](#moving-from-catsv3-or-desoto)); its `cage-kiosk` has the same name, and step 4 replaces it.
- **Two monitors on one computer:** Cage stretches the page across both. Put `-m last` after `/usr/bin/cage` to use one.

Cage is not a lock. Someone with a keyboard can still close the page (it reopens in a few seconds) or use the browser's shortcuts, so leave only the scanner plugged in.

Tried on a virtual PC running Ubuntu 24.04 with a simulated scanner, not yet on a Raspberry Pi.

### One tall screen: hallway display on top, kiosk underneath

`combo.html` stacks the hallway display (top) and the kiosk (bottom) on one screen, so a single Pi and a single monitor do both
jobs. Point the kiosk browser at it instead of `/`:

    http://localhost:8000/combo.html                     a normal, upright screen
    http://localhost:8000/combo.html?rotate=90           screen turned on its side (use rotate=270, or rotate=-90, if the picture is turned the wrong way)
    http://localhost:8000/combo.html?rotate=90&split=40  give the display 40% of the height (20 to 80)

With the installer: `./deploy/pi-install.sh --split --rotate 90`. With [Cage](#full-screen-with-cage-no-desktop), put that URL on the `ExecStart` line
in place of `http://localhost:8000/`. The page turns itself with CSS because `cage` cannot rotate a screen, and touch still lands
on the right place. The display half is look-only (touches on it do nothing, so they can't take keyboard focus from the
scanner), and scanner keystrokes are passed to the kiosk half whichever part has focus. The clock bar and status footer are
hidden in this view.

### Hall sensor / reed switch wiring

`CLASSROOM_GPIO_PIN` (default 17 = physical pin 11, set by the installer in `.env`) is the BCM pin that reads the pass.
The pin is read with its internal pull-up, so **docked = pin pulled to ground**. Two ways to wire it:

- **Reed switch (simplest, no power):** one wire to GPIO 17 (pin 11), the other to ground (pin 9). A magnet in the
  pass closes the switch while the pass sits in its dock.
- **Hall sensor, e.g. A3144 (open collector):** VCC to 5 V (pin 2), GND to ground (pin 9), output to GPIO 17
  (pin 11). The Pi's pull-up lifts the output to 3.3 V, which is safe for the pin. It needs 4.5 V or more to run, so don't
  power it from 3.3 V.

**Test controls** (Settings → Sensor and Testing): set to **Hide** for the real classroom: the kiosk shows no Take pass / Return pass buttons or
type-an-ID box, and the server refuses simulator requests. **Show** is for testing. A fresh install on a Pi with a sensor starts
on Sensor with the controls hidden; a laptop starts with them shown.

**Pass length:** admin **Settings → Pass Length** (1 to 60 minutes). It applies from the next trip: a student who is already out keeps
the length they started with, and each trip in the log remembers the length it was given.

**Shut down / Restart:** admin **Settings → This Computer**. It needs a one-time rule on the Pi that lets the server's
user run exactly `systemctl poweroff` and `systemctl reboot`. A fresh `./deploy/pi-install.sh` adds it. For an install you already have, run
`./deploy/pi-install.sh --power-only` and then `sudo systemctl restart classroom`. On a Mac or any computer without that rule the
buttons stay greyed out with a note saying why. A trip that is open when you shut down is kept in the log as "No return logged".

**Sensor test:** admin **Settings → Sensor and Testing** shows the sensor's live reading (docked / out), a count of changes,
the shortest gap between changes and a list of recent readings. Lift and replace the pass a few times: each lift and
each return should add exactly one row. Rows closer than half a second are flagged as flicker. It works on the Pi that
has the sensor and keeps recording even while the simulator is on. (Changes shorter than 0.1 s are filtered out before
they get here.)

The Pi 400's header is on the back and unlabeled, so verify pin positions with a Pi 400 pin chart or by running
`pinout` before connecting wires. Then turn the simulator off in the admin **Settings** (a fresh install with a sensor
configured already starts on Sensor).

## Try it at scale with fake data

    python tools/make_roster.py 6 28 > rosters/scale-test.json     # 6 periods x 28 students, with IDs
    mkdir -p data && cp rosters/scale-test.json data/roster.json
    python tools/make_trips.py --roster data/roster.json --days 60 --reset   # fake trip history
    ./start.sh

Open `/#3` to jump the kiosk straight to period 3. Delete `data/` to go back to a clean slate.

## Test

    pytest

## Renaming

The name shown to people is one line in `classroom/branding.py` (or set `CLASSROOM_APP_NAME` in `.env`), plus the title of this file.
The package, settings, service and data files have neutral names, so nothing else has to change.

## License

GPLv3, the license Desoto already used. See [LICENSE](LICENSE).

The fonts in `classroom/static/fonts/` (Lobster, Montserrat, Bebas Neue and Space Mono) are under the SIL Open Font License. Each one's license is in that folder.
