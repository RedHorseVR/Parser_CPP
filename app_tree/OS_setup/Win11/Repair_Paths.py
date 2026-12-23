"""Z 2.20.25.45 (Luis): the Windows baseline that removes the paths Windows left in a project (a dead Python environment, the Store alias, a stray quote, a drive and a folder of another computer)
and writes what it found and did. Zygote's file, blue, put back by every core update: a project that needs more adds its own file beside it.

Called by Launch_Project.py (the project's setup rocket, before Zygote opens the project) and by Zygote's own hard update and wiring panel: ONE function, run(). The scan itself is Zygote's win_repair.py, found through
the variable ZYGOTE_LOCATION (the only place this file learns where Zygote is: no path is written here). Standard library only. Started by the person (the rocket, the panel); nothing here runs by itself.
Every line is also appended to the project's .zygote/logs/setup.log."""
import datetime
import os
import sys
from pathlib import Path

LOG = Path('.zygote') / 'logs' / 'setup.log'


def zygote_app():
    """Zygote's app folder, from ZYGOTE_LOCATION. Loud when the variable is not set or names a folder without win_repair.py."""
    place = os.environ.get('ZYGOTE_LOCATION', '')
    if not place:
        raise RuntimeError('The variable ZYGOTE_LOCATION is not set, so the repair cannot find Zygote. Run Zygote\'s own Setup once on this computer (it writes the variable).')
    app = Path(place) / 'app'
    if not (app / 'win_repair.py').is_file():
        raise RuntimeError(f'ZYGOTE_LOCATION names {place}, which has no app\\win_repair.py. Run Zygote\'s own Setup again.')
    return app


def write_log(project, lines):
    """Append the lines, each with the time, to the project's setup.log (made when it is not there)."""
    path = Path(project) / LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')
    with open(path, 'a', encoding='utf-8') as handle:
        for line in lines:
            handle.write(f'{stamp}  {line}\n')


def run(project, app=None):
    """Scan the project and repair what can be repaired (a dead environment is removed: Zygote builds it again when the project opens). Returns the lines; they are in setup.log too.
    `app` is Zygote's app folder (Zygote itself hands it in); the rocket gives none and it is read from ZYGOTE_LOCATION."""
    app = zygote_app() if app is None else Path(app)
    if str(app) not in sys.path:
        sys.path.insert(0, str(app))
    import win_repair
    lines = [f'Path repair of {Path(project).name}: scan started.'] + win_repair.repair(project) + ['Path repair: done.']
    write_log(project, lines)
    return lines


def main(argv):
    """Run by hand: python Repair_Paths.py <project folder>. Prints the lines."""
    if len(argv) != 1:
        print('Give the project folder: python Repair_Paths.py <project folder>')
        return 1
    for line in run(argv[0]):
        print(line)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
