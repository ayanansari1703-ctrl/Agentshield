from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.core.roles import Role


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    # SecretStr so the password never shows up in a repr() or a validation error log.
    password: SecretStr = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: Role


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    # Seconds until the token expires.
    expires_in: int
    user: UserOut
