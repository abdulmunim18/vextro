import re
from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.core.security import validate_password_strength


USERNAME_PATTERN = re.compile(r"^[a-z][a-z0-9._]{2,29}$")


class UserRegister(BaseModel):
    """Data required to register a Consumer or SME account."""

    email: EmailStr

    password: str = Field(
        min_length=8,
        max_length=128,
    )

    account_type: Literal["consumer", "sme"] = "consumer"

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return validate_password_strength(value)


class UserResponse(BaseModel):
    """Safe user information returned by the API."""

    id: int
    full_name: str
    username: str | None = None
    email: EmailStr
    roles: list[str]
    is_active: bool
    is_verified: bool
    # False for accounts that have only ever signed in with a provider.
    has_password: bool
    created_at: datetime


class UserLogin(BaseModel):
    """Credentials required to authenticate a user."""

    email: EmailStr

    password: str = Field(
        min_length=1,
        max_length=128,
    )


class TokenResponse(BaseModel):
    """Authentication response containing session tokens."""

    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserResponse


class RefreshTokenRequest(BaseModel):
    """Request containing a refresh token."""

    refresh_token: str = Field(
        min_length=20,
        max_length=500,
    )


class MessageResponse(BaseModel):
    """A safe status message for an authentication action."""

    message: str


class RegistrationPendingResponse(MessageResponse):
    """Response after an email verification OTP has been sent."""

    email: EmailStr
    expires_in: int


class EmailVerificationRequest(BaseModel):
    email: EmailStr
    otp: str = Field(pattern=r"^\d{6}$")


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=500)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


class ProfileUpdateRequest(BaseModel):
    """Profile fields a signed-in user may change about themselves."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    full_name: str | None = Field(
        default=None,
        min_length=2,
        max_length=120,
    )
    username: str | None = None

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str | None) -> str | None:
        """Store usernames in lower case; an empty value clears it."""

        if not value:
            return None

        normalized_value = value.lower()

        if not USERNAME_PATTERN.fullmatch(normalized_value):
            raise ValueError(
                "Username must be 3 to 30 characters, start with a "
                "letter, and use only letters, numbers, dots or "
                "underscores."
            )

        return normalized_value

    @model_validator(mode="after")
    def require_update_field(self) -> "ProfileUpdateRequest":
        if not self.model_fields_set:
            raise ValueError(
                "At least one profile field must be provided."
            )

        if (
            "full_name" in self.model_fields_set
            and self.full_name is None
        ):
            raise ValueError("Name cannot be empty.")

        return self


class ChangePasswordRequest(BaseModel):
    """Replace the password of a signed-in user."""

    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        return validate_password_strength(value)


class OAuthExchangeRequest(BaseModel):
    code: str = Field(min_length=20, max_length=500)
