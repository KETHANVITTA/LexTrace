"""Role permissions.

Role       upload  query  delete own  share  download  redacted view  admin API
lawyer       yes    yes      yes       yes     yes         no           no
paralegal    no     yes      no        no      yes         no           no
client       yes    yes      yes       no      yes         no           no   (own documents only, never shared ones)
viewer       no     yes      no        no      no          yes          no
admin        yes    yes      yes       yes     yes         no           yes  (can open any document; every such access is audited)
"""

ROLES = ("lawyer", "paralegal", "client", "viewer", "admin")

PERMISSIONS: dict[str, set[str]] = {
    "upload": {"lawyer", "client", "admin"},
    "query": set(ROLES),
    "delete": {"lawyer", "client", "admin"},
    "share": {"lawyer", "admin"},
    "download": {"lawyer", "paralegal", "client", "admin"},
    "admin": {"admin"},
}
REDACTED_ROLES = {"viewer"}
SHAREABLE_TO = {"lawyer", "paralegal", "viewer", "admin"}  # clients only ever see their own documents


def can(role: str, permission: str) -> bool:
    return role in PERMISSIONS.get(permission, set())
