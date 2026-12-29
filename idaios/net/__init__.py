"""The Domain network: nodes that find, trust and reach each other.

* :mod:`.peers`    the nodes this one trusts, and the ssh files made from that
* :mod:`.connect`  finding a node's address (mDNS, then host names)
* :mod:`.remote`   running things on another node over ssh
* :mod:`.join`     CTNODE and UCTNODE: nodes introducing each other
* :mod:`.mount`    another node's files at ``/net/node-<id>``
* :mod:`.info`     what a node says about itself, and its Docker containers
* :mod:`.map`      who is on which network, for NETMAP

There is no IdaiOS daemon.  Everything goes over ssh, with a key and a list of
host keys of IdaiOS's own in ``~/.ssh/idaios``.
"""
