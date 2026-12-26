import hashlib
import hmac
import secrets
from datetime import timedelta
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.config import settings
from app.errors import CommerceError
from app.models import User, Profile, Cart, AuthSession
from app.models.user import utcnow
from app.schemas import ProfileInput, SignupInput, LoginInput, ProfileUpdate
from app.services.location import resolve_address


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def password_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    value = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${value.hex()}"


def password_matches(password: str, encoded: str) -> bool:
    try:
        algorithm, salt, expected = encoded.split("$")
        if algorithm != "scrypt":
            return False
        value = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1
        )
        return hmac.compare_digest(value, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


def issue_token(db: Session, user_id: UUID) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        AuthSession(
            token_hash=digest(token),
            user_id=user_id,
            expires_at=utcnow()
            + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        )
    )
    return token


def create_account(db: Session, data: ProfileInput, *, evaluation: bool = False):
    address = f"Evaluation location, {data.city}" if evaluation else data.address
    lat, lng, source = resolve_address(data.city, address, evaluation=evaluation)
    user = User(
        email=None if evaluation else str(data.email).lower(),
        password_hash=None if evaluation else password_hash(data.password),
        is_eval=evaluation,
    )
    try:
        db.add(user)
        db.flush()
        db.add(
            Profile(
                user_id=user.id,
                diet=data.diet,
                allergens=data.allergens,
                city=data.city,
                budget=data.budget,
                address=address,
                lat=lat,
                lng=lng,
                location_source=source,
            )
        )
        db.add(Cart(user_id=user.id))
        token = issue_token(db, user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommerceError(
            "ACCOUNT_EXISTS",
            "Account could not be created; email may already exist.",
            409,
        ) from None
    return {"token": token}


DUMMY_HASH = password_hash("not-a-real-account")


def login(db: Session, data: LoginInput):
    user = db.scalar(select(User).where(User.email == str(data.email).lower()))
    valid = password_matches(
        data.password, user.password_hash if user and user.password_hash else DUMMY_HASH
    )
    if not user or not valid or user.is_eval:
        raise CommerceError("INVALID_CREDENTIALS", "Invalid email or password.", 401)
    token = issue_token(db, user.id)
    db.commit()
    return {"token": token}


def authenticate(db: Session, token: str) -> UUID:
    if not 20 <= len(token) <= 256:
        raise CommerceError("UNAUTHORIZED", "Missing or invalid bearer token.", 401)
    auth = db.get(AuthSession, digest(token))
    if not auth or auth.expires_at <= utcnow():
        raise CommerceError(
            "UNAUTHORIZED", "Missing, invalid or expired bearer token.", 401
        )
    return auth.user_id


def lock_user(db: Session, user_id: UUID):
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise CommerceError("UNAUTHORIZED", "User not found.", 401)
    return user


def get_profile(db: Session, user_id: UUID) -> Profile:
    profile = db.get(Profile, user_id, populate_existing=True)
    if not profile:
        raise CommerceError("PROFILE_NOT_FOUND", "Profile not found.", 404)
    return profile


def profile_view(profile: Profile):
    return {
        key: getattr(profile, key)
        for key in (
            "user_id",
            "diet",
            "allergens",
            "city",
            "budget",
            "address",
            "lat",
            "lng",
            "location_source",
            "version",
        )
    }


def update_profile(db: Session, user_id: UUID, data: ProfileUpdate):
    user = lock_user(db, user_id)
    profile = get_profile(db, user_id)
    changes = data.model_dump(exclude_none=True)
    city = changes.get("city", profile.city)
    address = changes.get("address", profile.address)
    if city != profile.city and "address" not in changes:
        raise CommerceError(
            "ADDRESS_REQUIRED", "Provide a new address when changing city.", 422
        )
    if city != profile.city or address != profile.address:
        lat, lng, source = resolve_address(city, address, evaluation=user.is_eval)
        profile.lat, profile.lng, profile.location_source = lat, lng, source
    if any(getattr(profile, k) != v for k, v in changes.items()):
        for key, value in changes.items():
            setattr(profile, key, value)
        profile.version += 1
    db.commit()
    return profile_view(profile)
