"""Sammel-Import aller Modelle, damit Alembic die Metadata kennt."""
from .auth import (  # noqa: F401
    ApiToken,
    RoleScope,
    SignupCode,
    SignupInvite,
    User,
    UserRecoveryCode,
    UserSession,
    UserToken,
    UserTotp,
)
from .backup import UserBackup  # noqa: F401
from .course import (  # noqa: F401
    Course,
    CourseMedia,
    CourseMember,
    CourseVersion,
    ExportJob,
    H5PContent,
    MediaAsset,
    MediaJob,
)
from .oauth import (  # noqa: F401
    OAuthAuthorizationCode,
    OAuthClient,
    OAuthRefreshToken,
)
from .system import AppSetting, AppUpdate, AuditLog  # noqa: F401
