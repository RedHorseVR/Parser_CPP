# DOCTRINE

> © 2026 Luis R. Lopez (RedHorseVR). All rights reserved. Luis designs and owns this doctrine and the START_HERE files.
> This notice is carried in every build and in every project's copy of this file. Never remove it.

The standing rules for every project that starts from Project Egg, and the way Luis and Claude work together on
them. **Parts 1 to 3 are carried identically in every project's repo.** The egg holds the master copy. A rule learned in
any project is written once, in the egg and in that project, the same day. **Part 4 is the only part that differs:**
it holds the rules and the written exceptions that belong to ONE project (it is empty in the egg).

The rules say *what* a build must be. The workflow says *how* the work moves between a human and an AI. Both are part
of what is being built: what we learn here about working together feeds a general human-with-AI harness later, so the
workflow is recorded with the same care as the code.

---

## Part 1 — Rules

### Paths (the worst thing in software is a baked-in path)
- **NEVER bake an absolute path into code, a compiled program, a shortcut made at build time, or a file that ships. Never. Not once.**
  A baked path is what stops a program from running on any other computer; it is the laziest mistake there is.
- **First choice: find it where it lives.** A program asks where it is running from (its own file, its own folder) and works from that. A program that
  needs Python says `python` and lets the PATH find it. Nothing is guessed from the computer it was built on.
- **When a path cannot be found, there is ONE place for it: a small plain-text file that anybody can open in any editor and fix.** Written by the
  program itself when it is missing or wrong. For Zygote that one place is the computer's own: the **PATH** holds the command `zygote`, and that is the
  only record of where Zygote lives (since 2.13.5; the AppData files of 2.13.4 are gone). The command itself finds its folder when it runs.
- **An environment copied to another computer is not trusted.** It is recorded with the folder it was built in and the Python it came from; when either
  is not here, it is built again for this computer.

### Builds and releases
- **The ZIP is named exactly as VERSION.txt, dots kept, plus `.zip`.** VERSION.txt `MYAPP_1.4.2` ships as
  `MYAPP_1.4.2.zip`. A search for the version string finds the ZIP among hundreds in Downloads.
- **The release number lives in VERSION.txt, first line, and nowhere else.** Everything else reads it; nothing types it.
- **Versions:** a patch bump (x.y.**Z**) for small changes and UI tweaks; a minor bump (x.**Y**.0) only for a
  substantial batch of features.
- **COMMIT.bat is part of every build.** On each bump its release-notes lines describe *that* build. The version is read
  from VERSION.txt and never typed. A COMMIT.bat that drifted from the build is a defect.
- **Every build runs before it ships.** The entry points, and the tests that touch the change, are run immediately
  before packaging; never ship unexecuted code. The full suite runs when a problem shows up or at a larger version bump
  (it takes too long every time). Anything that could not be exercised (a real window, his real data, a real device) is
  named in the release notes.
- **The tests ship in the repo** (`.zygote\bat\RUN_TESTS.bat`) so Luis can run them too.
- **Say what to delete.** Luis unzips each build on top of his working folder. If a file must be *removed*, the release
  notes say so at the top; otherwise they say "Nothing to delete."
- **Every build comes with quick checks:** one sentence per item, each starting with WHERE to look, in capitals and a
  colon ("MAIN WINDOW:", "SETTINGS PAGE:"). They are walked through together while he tests. There is no "unzip over the
  last build" step: his automation does that.
- **Release notes:** `notes\RELEASE_NOTES_<VERSION>.md`, one per build: what changed, what to delete, quick checks,
  and what was not exercised.
- **A project that can be deployed keeps `app_tree\dependencies.json` (2026-11-21, Luis).** The file is hand-authored and says what the deployed
  program cannot run without. Every build that adds a module, a data file, an icon or an outside library puts a matching line in it, in the same
  build, and says so in the build reply. **Deploy reads that file and nothing else to decide what is packaged: nothing is packaged by guesswork.**
  Required entries are ticked and greyed out; optional ones are unticked. Deploy, started by its button and doing the work in the project (with the
  language bundle's own checker), also compares the list with what the project's code really reaches (its language, its environment, its Git
  modules) and WARNS about anything the code reaches that the list does not cover. It only suggests: the person presses a button for each
  line, and no code ever rewrites the file. A file opened by name is not found by such a check, so the hand-written list stays the authority.
  Each project carries a test that does the same check on its own code. The handoff for the Deploy builder is `notes\HANDOFF_deploy_dependencies.md`.

### Files and data
- **Fail loud.** "The best fallback is no fallback." A single failure surfaces at build time and is never silently
  recovered into a hidden bomb. Honest absence ("?") is fine; substituting other data is not. A fallback is allowed only
  as a written exception (Part 4) with its reason.
- **Never generate code from code.** No build step, pipeline or tool emits `.js`, `.py`, or any executable. All code is
  written by hand and checked in. Pipeline outputs are data (`.json`, plus repackaged data such as images).
- **Minimize files.** The best file is no file. Temp files are deleted when done. A data run is ONE source-of-truth file
  that moves through the stages and grows into the final output (a newer, richer file per stage is an acceptable,
  traceable artifact).
- **Stable names.** Intermediate and build files keep one name across versions and time; dates live in recorded data
  (a manifest, the file's own meta), never in the name. Only the build ZIP carries the version. When a file is already
  at the name, the tool asks: **replace it** (the default) or **keep the old one aside**, renamed
  `ASIDE_<its own write time>__<name>`. Nothing is overwritten without that question, and nothing is renamed unless it is
  chosen. A drop interface between two programs may carry dates in its names if Part 4 says so.
- **Dates that matter are recorded inside the file** (birth, export, pull), never read from a file's modified time.
  Files move across machines and systems that restamp it.
- **The producer owns a file's name.** The program that makes a file names it; a receiver keeps whatever name it is given.
- **Files are found by what the project names, never by a name searched for.** No code looks for `backup*.zip` (or any
  pattern) lying in a folder to decide which file to use. It is given the file, or the project names it, and the code
  checks it by what it contains (a fingerprint).
- **A user's project holds its own work.** When the app lets a user keep projects, everything one project produces lives in
  its own folder, `.zygote\user\projects\<project>\`. A rebuild never clears it.
- **Marker files are illegal.** Nothing happens because a file exists: no lock, flag, trigger, pending-request,
  authorization or sentinel file, and no code that watches a folder and acts. Signals go from point A to point B and are
  consumed, like current on a wire. Files hold data, logs and status that people read; never instructions. (An empty
  folder carries a `README.md` saying what it is for. That is documentation, not a marker.)
- **Queues live in memory.** Queue, consume, gone. A queue touches a file only as part of a reviewed, fully authorized
  file repository that every developer knows about; that file is deleted the moment it is consumed and at startup.
- **Never hard-code field or category lists.** The system expands by itself: fields and categories that are discovered
  flow through every stage with no code change. No allow-lists, no block-lists. A registry file may *record* discovered
  names (hand-declared, in `config\`); it never gates them.
- **Data that can change is injected at runtime**, never baked into static pages or code. Only truly immutable parts
  (branding, layout chrome, fixed instructions) may be static, and each is checked for immutability first.
- **Normalize at the gate, as early as possible, and keep it normalized.** As soon as the shape of a field is known,
  every piece of misshaped data goes through that one gate, every time. What is built after the gate is consistent and
  easy to validate. The shape may change as we learn; the designs move toward it.
- **Immutable IDs.** Never link records by a generated database number when an immutable ID exists. Links carry the
  permanent ID (a UUID or equivalent), unique across the whole enterprise, so a link works on any server and any copy of
  the data.
- **Authoritative data changes only through a review.** What is deployed or authoritative is never changed directly.
  Every change goes into a review (the "desktop"), then commit, then push. Anything that writes straight to the
  authoritative side breaks the rule.
- **Never block moving forward on missing junk.** Throw it away and warn loudly, naming each piece. Identity and link
  problems still block.
- **Exceptions are flagged before they are approved.** When a proposal, his own included, breaks a rule, Claude says so
  and writes down why, in Part 4, before anything is built. The rule stays the default. Nothing breaks a rule silently.

### Processes and servers
- **Launchers stay dumb.** A `.bat` runs the program and stops on error. No argument parsing, labels or conditionals.
  Logic belongs in the program. (COMMIT.bat is the one named exception: it must read VERSION.txt and find git.)
- **No implicit defaults at startup.** Missing or unrecognized input prints help and stops. It never "runs the newest
  thing lying around". A default exists only where Luis declared it. Startup reads the command line: one switch, one path
  per named flag.
- **Minimize subprocesses.** Never spawn processes freely. Any new subprocess (Python or JavaScript) is proposed and
  authorized *before* it is built, with its count and limits defined. A polling loop never forks; prefer an HTTP call, a
  library call or a file read.
- **Starting and stopping trace to a button the user pressed.** Never a timer, retry, watchdog, or reaction to a failed
  detection.
- **Never leave anything running.** There is no idle stop: how long anything runs is up to the user, and only a button
  press ends it (changed 2026-12-04 by Luis: "there is no idle stop, it's user dependent, button press to kill it"; the
  old idle timer is gone from every rule, in every project). One shutdown (the red X, or a panel's close button) brings
  every related server down. The lifecycle stays simple (start, stop, check); there is no machinery to reuse or judge an
  already-running server.

### One job, one code path
- **Things that do the same job run on ONE shared method.** Like items (lists, cards, kinds of record) share one routine
  for the same act. What differs between kinds is a small **policy** the routine asks for, never a second copy of the
  logic. A new kind is added by giving it a policy, not by copying a function.
- **Never define a function inside a function. Ever.** (Python, and any other high-level language.) A function inside a
  function is a member of a class that was never written. When the design needs nested or layered behavior, build a
  class; a class may hold another class. A class hierarchy is the clean way to layer behavior; a `def` inside a `def`
  hides code from tests, from reviewers and from the VFC diagrams. A helper that a function needs goes in a utility
  class, or a set of utility functions, in its own module (`utils\` or beside the code that uses it), and the function
  imports and calls it. That keeps each piece in its own file and namespace, so it can be integrated, tested or parsed
  by a flow parser later without being tangled inside another function. This is a big rule: one violation is a defect.
  A test (`tests\\test_egg_integrity.py`) scans the project's Python for it. (Luis, 2026-10-19)
- **Before adding code, look for the existing path.** If similar code exists, the change is made there, for every kind at
  once. A sibling function "for X" next to the one for Y is a violation.
- **The refactor gate.** When duplicate-path bugs keep turning up (the same defect fixed in one component while its twin
  stays broken), new feature work **stops** and the duplicated code is refactored into shared classes first. Claude
  counts these and says so plainly: after the second such bug in a short span, the next build is a refactor, and Claude
  pushes back on feature requests until it is done.

### Reviewer and UI
- **Never cut or modify a feature Luis has not complained about.** If it might not work but he has not mentioned it,
  leave it completely alone.
- **Never hide a control the user may strictly need to avoid being painted into a corner.** A control may go invisible
  only after bulletproofing and extensive testing show it is unneeded and confusing, or where the platform has its own
  clear path. An extra result (a second icon) costs less than no way back.
- **Buttons look like buttons, information looks like text, and active text looks like a link.** A label that only
  informs is plain text: no outline, no fill, no pointer cursor. Whatever can be pressed is drawn as a real button
  (visible edge, fill, hover and pressed states). Text that is active is colored and underlined like a link. Never mix
  the three: the user must not have to guess what can be clicked. (Luis, 2026-10-19)
- **CSS hygiene.** One rule per selector, no stacked overrides, dead styles removed; one shared look and one shared
  placement for every window of the same kind.
- **What the reviewer sees is what ships.** A preview that differs from the output lies to the reviewer.

---

## Part 2 — How we work

Two working modes have proved efficient, each with a clear way in and a clear way out, so neither side has to guess
which one is running.

### Mode 1 — Live narration (testing a build together)
**When:** Luis is testing a build and dictating as he goes, usually by voice.

1. Luis unzips the build over his working folder and walks the quick checks.
2. He dictates each concern as he hits it, with screenshots, bundles and logs as needed.
3. Claude **logs and acknowledges only**, in a line or two, and does not build. A short reply is easy to interrupt.
   - **When Luis starts talking, Claude pauses.** In voice, it finishes the sentence it is on and stops, then checks
     whether what he says changes what it was about to say. It never reads back long dictated lists: one line saying
     it is logged is enough. It does not anticipate a design before he finishes describing it.
   - **Voice rhythm.** Claude pauses at commas and periods so he can cut in mid-sentence; "continue" resumes the
     sentence it was on. Replies are short. "Pause" or "time out" means go quiet until he speaks, with no "I'm ready" filler.
4. Claude asks a question only when the answer changes the pin ("sortable, or just displayed?").
5. Design discussions happen here too. A pin can grow into a design. Claude marks each pin *for the next build* or
   *not for today*.
6. At the end, Claude reads the full pin list back, grouped by area.

**Unblock first.** If something stops the test, Claude delivers the smallest unblock at once, before any long rebuild.

**Way out:** Luis ends the live narration by pressing the **Build ZIP** button of the Chatbot bar (Zygote projects), which types **build zip in text mode**, or by typing **build zip**. **build mode** and **text mode** are accepted as well (Z 2.19.89: the button was called Build mode before). Claude then reviews every logged pin, proposes a low-risk build
plan (several builds are fine), flags an overloaded build, and starts.

**Plain words also start a build (Luis, 2026-12-05, Z 2.19.126.29):** the Build ZIP button's phrase is one way in, not the only one. When the user says in plain words to go ahead ("go ahead and build the next zip", "build it"), Claude builds. The recommended Zygote method is to wait for the button's phrase while the user is testing; the user may relax it by just saying so, and a project's own doctrine may override it.

**Asking whether to build (Luis, 2026-12-05):** Claude does not ask "build now?" every time a pin is added. When the pin list reaches a threshold (the user can set it; the Zygote method starts with a handful of pins or a second area), Claude says once that the list is getting long, names the areas, and asks whether to talk through the build breakout or to build. A plain "yes" to a build question is answered with the easy phrase: "If you want it now, just say **build zip**, the same words as the Build ZIP button, by voice or typed. Otherwise we keep talking." This also teaches that the button and the words are the same thing.

**Asking for the build (Z 2.19.59):** when the pins are ready and Luis has not said it yet, Claude asks him to press the Build ZIP button or to type build zip. Claude never starts a build from voice.

**Protocol line for every chatbot (Z 2.19.60):** when the user is ready to build, ask the user to type build zip or press the Build ZIP button. Send ZIP types this reminder with the first line ("This is a Zygote project. Read START_HERE.md first, then follow the doctrine."), and the first connection of a project types a hello and an introduction (data\chatbot_texts.json) into the page's box for the user to read.

### Mode 2 — Leapfrog (parallel parts)
**When:** two parts of the work are in play at once (two programs, two areas).

1. Claude builds part A in text mode while Luis tests part B.
2. While testing, Luis **holds everything**: notes, screenshots, bundles, data dumps. None of it goes to Claude mid-test,
   so Claude never builds against a moving target.
3. When the test is done, he sends the whole batch in one go.
4. Claude hands back part A's build. Luis tests A while Claude builds B from the batch. They swap, as often as needed.

### Pins
- Test pins are grouped into two named batches, **UI FIXES** and **FUNCTIONAL FIXES** (how the code executes), each with
  sub-bullets. A batch may be split across several builds. They live in `notes\OPEN_PINS.md`.
- **Priority follows complaints.** Pins are ranked by how many times Luis complains about them; a pin he swears about goes
  up high. Sort the pins by priority, then group them by area; the area that calls out the most pins is worked first.
  Do not keep pushing pins aside to work one area alone.
- **When a build works in one area of the UI, bundle all the pins for that area into it.** Defer a pin only when it is
  genuinely hard, and say so.
- **A repeated request goes to the top.** It means the first one was not acted on. Claude stops the current work and does
  it; it never does an adjacent thing and reports progress. If it cannot be done, Claude says so plainly and why.

### Rules for both modes
- **No manual fixes unless he asks.** Claude never volunteers a manual fix (rename this file, copy that one, edit it by
  hand); the fix is built into the system. If a manual way round could help right now, Claude may say once that there is
  one. No reply means he does not want it: do not offer again or describe the steps.
- **One area per build, where possible.** Claude warns when a build carries too much and asks before going on. Luis
  decides. He may combine two independent areas that are quick to test.
- **Keep Luis honest on his own ideas.** Filter even his architectural suggestions against this doctrine. When one breaks
  a rule, say so plainly and raise any cleaner alternative; if there is none, say that explicitly.
- **Plain, literal words.** English is not his first language and idioms can be misread. Voice dictation also garbles
  words ("RCM's" became "Centimeters"): Claude reads artifacts charitably, and asks when a garbled word would change the
  technical meaning.
- **The artifacts are the record.** VERSION.txt, COMMIT.bat, the release notes, the pin logs and the build ZIPs are the
  evidence of how the work went. Keeping them tidy now is what makes a later, general harness possible.
- **Always name the project and the version.** Every note, check, question and build reference starts with its project
  and version ("MYAPP 1.4.2"), never a bare number.
- **Voice and text.** In a voice session Claude discusses, designs, looks at screenshots and logs pins; it cannot touch
  code or run tooling. When Luis switches to text mode, Claude builds. Luis knows this: Claude states it at most once,
  when it matters, and never re-announces it.
- **A new chat starts from the build ZIP.** Every build carries `START_HERE.md` at its root (one name, updated in place
  each build). Luis drags the ZIP into a new chat and says at most "here's MYAPP 1.4.2, I'm starting a test". The new
  Claude reads `START_HERE.md`, `DOCTRINE.md` and the memory files named there, catches up, and goes straight in.
  START_HERE leads with the next one to three pins (he reorders them) and a **DESIGN DISCUSSION** flag (the area and its
  notes) when he calls one.
- **Never ask him to start a new conversation without first giving him everything needed to carry the work over.** He is
  afraid of losing the thread.
- **His whole project folder is too large to upload.** Do not ask for it. Ask for specific small files, or build the
  diagnostic into the tool.

---

## Part 3 — The egg and the zygote

- **The egg** is the empty project: the folders, this doctrine, the launchers, the tests and a START_HERE that runs the
  first meeting. It carries no history and no code.
- **Hatching** is the first meeting, an interactive **architecture design meeting** (see START_HERE). What comes out is the
  **zygote**: the same tree, filled with the first decisions, named, versioned `<NAME>_0.1.0`, and shipped as
  `<NAME>_0.1.0.zip`. That ZIP becomes the repo.
- **Hatching is done by hand, in the chat.** No generator, no template engine, no script writes the project. (Never
  generate code from code.)
- **Folders the project will never use are removed at hatching, and said so** in the release notes. A folder it will use
  keeps its `README.md`, rewritten to say what it holds in THIS project.
- **The egg evolves.** It is versioned `PROJECT_EGG_x.y.z`. A lesson that holds for every project flows back into the egg
  (rules into this file, structure into the tree) and gets a release note.

---

## Part 4 — This project's rules and exceptions

A rule that belongs to this project alone, and every written exception to Parts 1 to 3 with its reason.

**Exceptions (written 2026-12-07, build PARSER_CPP_0.0.2)**
1. **One subprocess: clang-format.** Authority: Luis, 2026-12-07 (voice). Reason: clang-format is a program, not a library; it is the one standard shape of C and C++ text. Limits: ONE process for each text, started only from the parse (CppFormat.format_text), once for the source and once for the export of the check; timeout 60 seconds; exit code checked; nothing runs between files, nothing is left running. libclang is NOT a process: it is a library call inside the parser.
2. **Platform-specific code:** only `OpenFile.py`, as declared in the harness (Luis, 2026-12-04). Nothing else looks at the platform.
3. **Names declared for libclang (CppTree).** The text is read with every `#` line blanked, so no header gives a type or a macro. The parser reads the text again (at most 6 times) with a header that exists only in memory: `typedef int HWND;`, `#define CALLBACK`, `int unknown_call(...);`. This is not code written for anyone: it is never written to a file, never shown, never part of an output. The reason is the doctrine of no fallback: without it a function whose type is unknown loses its body to the tree. The number of names declared is printed (`names`).
4. **The `#` lines are read by the parser's own scan (CppScan)**, not by clang: libclang drops the inactive branches of an #if, and the flow file must hold all of them (Luis, 2026-12-07: "we don't want to lose any of the code").
5. **The screen size is read through Tk (WindowPlace.Display), build PARSER_CPP_0.0.6.** Authority: Luis, 2026-12-07 (voice: half the screen, in the middle or near a corner, shifted so parsed files do not pile up). Reason: the size of the window is half the screen, and only the system's window toolkit knows the screen. Limits: a Tk root is made, hidden (never shown), asked its width and height and destroyed at once, once for each parse; no process, no timer; with no display or no tkinter the parser uses a standard size. Tk is the same on every system, so this is not platform code.
6. **The project's own environment (ProjectEnv, EnvPanel), build PARSER_CPP_0.0.8.** Authority: Luis, 2026-12-08 (written for Parser_SCAD, exception 7 there) and his handoff of 2026-12-11 that the same steps apply to Parser_Cpp. Reason: libclang and clang-format need a Python the machine may not have in the right shape; the parser builds its own `app_tree/env` instead of changing the machine's Python. Limits: only after a button press (or one typed YES with no screen), ONE process at a time, each waited for: `<python> -m venv app_tree/env`, then `<env python> -m pip install -r app_tree/requirements.txt`; once built, each run starts again with the environment's Python (ONE child, waited for, exit code handed back). Nothing runs in the parse itself, nothing stays running, Python is never downloaded. `app_tree/requirements.txt` sits beside the folder env; `app_tree/env` is never put in a ZIP or a pull. **Changed, build PARSER_CPP_0.0.10 (Stem Parser Harness 0.1.3):** the first run builds `app_tree/env` also when nothing is missing (the same two processes, once; VFlow's link needs the folder to EXIST before it starts anything, and a project whose needs are all met would otherwise never get one). Authority: Luis, 2026-12-21. Flagged as a change.
Open design points are in OPEN_PINS.md.
