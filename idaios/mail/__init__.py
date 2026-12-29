"""Mail between the nodes of one person's network.

* :mod:`.box`    the mailbox, numbered text files in ``~/user_data/mail``
* :mod:`.post`   sending: the messages waiting on this node, and their delivery
* :mod:`.watch`  what the DM shows when mail arrives

There is no mail server.  A node hands a message to the node where the
mailbox is, over the ssh links the nodes have, and that node files it.  If it
doesn't answer, the message waits here and a small process goes on trying.
"""


class MailError(Exception):
    """Something about a message the person should be told."""
