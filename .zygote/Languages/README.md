# .zygote/languages

One `<LANGUAGE>.lang` file per language. The file names are the language drop list in Project settings (General): the code never lists languages.

Format: a block starts with `[NAME]`; each entry under it is one line, tab-indented (the reader trims). `<SEPARATOR>` on a line is a divider in a list or menu.

Every file carries the baseline blocks, in this order: RUNNERS, CHECKERS, BUILD, RUN, DEBUG, TOOLS, REQUIREMENTS (listed in `app/data/language_blocks.json`). The editor shows them in bold with a chevron and never deletes
them. A block for one system is made in the editor (right-click a heading: Create OS-specific) and is named with a dash and the system word, for example `[RUNNERS-WIN11]`; it is used only on that system.
The first build reads RUNNERS only. Most runners belong in the plain RUNNERS block.

The runner list of a project shows the entries of `RUNNERS-<this system>` first, then the entries of the plain `RUNNERS` block that are not already there. Nothing found: the
runner list says "No runners found". No language chosen: the runner list is empty.

REQUIREMENTS holds what the language needs to run: one line each (the minimum version, the compiler, the download address, what the project environment must install). Python: `python >= 3.10`.
Only a language with at least one runner (in RUNNERS or a RUNNERS-<system> block) is OFFERED for a new project and in the language drop list of Project settings.
