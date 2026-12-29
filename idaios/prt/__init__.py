"""Printing: text laid out as pages, and the queues of Ubuntu's printing system
(CUPS) on this node and the others.  The command is ``aegis/commands/prf.py``."""


class PrintError(Exception):
    """Something about printing the person should be told."""
