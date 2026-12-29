"""Backups: what WBAK, RBAK and BACKUP share.

:mod:`.archive`  the backup itself, a compressed tar file any Linux can read
:mod:`.tape`     a folder of numbered backups, which stands in for a tape
:mod:`.restore`  putting saved objects back on disk
:mod:`.nightly`  the settings and the run of the nightly backup
"""


class BackupError(Exception):
    """Something about a backup the person should be told."""
