"""A node of the Domain network, as the catalogue has it."""

KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI' + 'A' * 43


KEY2 = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI' + 'B' * 43


def record(nid, since=100.0, **more):
    return {
        'id': nid,
        'host': f'box-{nid}',
        'model': 'Pi',
        'user': 'grant',
        'hostkey': KEY,
        'userkey': KEY2,
        'since': since,
    } | more
