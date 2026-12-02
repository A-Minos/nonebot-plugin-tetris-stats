from ...utils.exception import NeedCatchError


class LeagueSnapshotNotFoundError(NeedCatchError):
    """No persisted TETR.IO league snapshot is available."""


class AliasConflictError(NeedCatchError):
    """别名已绑定到其他玩家。"""


class AliasNotFoundError(NeedCatchError):
    """找不到指定的别名。"""
