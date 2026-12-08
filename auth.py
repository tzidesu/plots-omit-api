from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from database import supabase

security = HTTPBearer()
ADMIN_ROLES = {"superadmin", "admin", "dept_head"}


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict:
    """Verify the Supabase JWT and return the matching user_account record."""
    token = credentials.credentials

    try:
        auth_response = supabase.auth.get_user(token)
        auth_user = auth_response.user
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        )

    if not auth_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        )

    account_res = (
        supabase.table("user_account")
        .select("user_id, username, role, faculty_id, section_id, auth_id")
        .eq("auth_id", str(auth_user.id))
        .limit(1)
        .execute()
    )

    if not account_res.data:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated user is not registered in user_account.",
        )

    return account_res.data[0]


def require_admin_role(current_user: dict = Depends(get_current_user)) -> dict:
    """Restrict schedule plotting, validation, and publishing to Dept Head / Admin / Superadmin."""
    role = (current_user.get("role") or "").lower()
    if role not in ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions. Only dept_head, admin, or superadmin can perform this action.",
        )
    return current_user