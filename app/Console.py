"""Console - the two things the parser says to a person at the console: a yes/no question, and "press Enter to close".
A question is printed as it is and one answer is typed. Only YES (or Y) says yes; NO, anything else, or a console with no input (closed) says no, and the no is printed. Nothing starts without a typed YES.
The same on the command line and inside Zygote: this code does not look for Zygote."""

import sys

YES_WORDS = ("y", "yes")
NO_WORDS = ("n", "no")


class Asker:
    @staticmethod
    def ask(question):
        """Print the question, read one answer. True only for YES."""
        print(question)
        try:
            answer = input("> ")
        except (EOFError, RuntimeError):  #   no input at all: closed (EOF) or no stdin object (a host that closed it)
            print("no answer: the console has no input, so this is NO.")
            return False
        word = answer.strip().lower()
        if word in YES_WORDS:
            return True
        if word not in NO_WORDS:
            print('not understood: "%s" is taken as NO.' % answer.strip())
        return False


def wait_for_enter():
    """Hold until Enter is pressed (a hold on a keystroke, not a timer). A console with no input cannot be waited on: it goes on."""
    try:
        input("Press Enter to close. ")
    except (EOFError, RuntimeError):
        print("")


def can_answer():
    """True when a person can type here: the input is a terminal. A closed input, no input object (pythonw) or a pipe is not."""
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except ValueError:
        return False
