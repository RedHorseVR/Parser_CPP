# Parser_Cpp

Version: PARSER_CPP_0.0.9

Auto-summarized from the code by Zygote: these are not the author's words.

Combine - the second pass of --combine: runs of linear rows become inline boxes. It runs on the finished rows, after the parser has mapped everything, just before they are written to disk; the check then reads the written file back, so a block the export cannot read back to the same code fails loudl… The source has 21 .py files, 1 .clang-format file.

## Install

Parser_Cpp is installed with Zygote (Zide), so install Zygote first: get it from https://github.com/RedHorseVR and run its setup (it writes the variable `ZYGOTE_LOCATION`). Then run `setup\Win11_setup.bat` (Windows), `setup/Linux_setup.sh` (Linux) or `setup/MacOS_setup.command` (macOS) in this project. The script finds Zygote, says what is missing if it cannot, and opens this project.

## For AIs

Read `START_HERE.md` first. It says how Parser_Cpp is built and what to do next, and it names the files that show how it works: the doctrine in `app_tree/notes/DOCTRINE.md`, the source in `app/`, the open pins in `app_tree/notes/OPEN_PINS.md`. Read them so you can help build it.

## For humans

Parser_Cpp is built under Zygote. Zygote (Zide) is a Python/Qt desktop window for building software together with AI chatbots. A project lives in one folder that the window shows as a workbench: it runs the program, keeps the Git history, and passes ZIPs and handoffs between you and the chatbots.
