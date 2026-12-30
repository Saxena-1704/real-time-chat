from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserBase(ORMModel):
    username: str
    email: str


class UserCreate(UserBase):
    password_hash: str


class UserRead(UserBase):
    id: int
    created_at: datetime


class UserPublicRead(ORMModel):
    id: int
    username: str


class ConversationBase(ORMModel):
    name: Optional[str] = None
    type: str


class ConversationRead(ConversationBase):
    id: int
    created_by: int
    direct_key: Optional[str] = None
    created_at: datetime


class ConversationMemberRead(ORMModel):
    id: int
    conversation_id: int
    user_id: int
    role: str
    joined_at: datetime


class MessageRead(ORMModel):
    id: int
    conversation_id: int
    sender_id: int
    content: str
    created_at: datetime


class RegisterRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("username must not be blank")
        return cleaned

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("password")
    @classmethod
    def reject_blank_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("password must not be blank")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class DirectConversationCreateRequest(BaseModel):
    user_id: int = Field(gt=0)


class GroupConversationCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    member_ids: list[int] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned

    @field_validator("member_ids")
    @classmethod
    def validate_member_ids(cls, value: list[int]) -> list[int]:
        normalized: list[int] = []
        seen: set[int] = set()
        for member_id in value:
            if member_id <= 0:
                raise ValueError("member_ids must contain positive integers")
            if member_id not in seen:
                seen.add(member_id)
                normalized.append(member_id)
        return normalized


class MemberAddRequest(BaseModel):
    user_id: int = Field(gt=0)


class ConversationMemberDetailRead(ORMModel):
    user_id: int
    username: str
    role: str
    joined_at: datetime


class ConversationDetailRead(ORMModel):
    id: int
    name: Optional[str] = None
    type: str
    created_by: int
    direct_key: Optional[str] = None
    created_at: datetime
    members: list[ConversationMemberDetailRead]


class ConversationListItemRead(ORMModel):
    id: int
    name: Optional[str] = None
    type: str
    created_by: int
    direct_key: Optional[str] = None
    created_at: datetime
    member_count: int


class MessageResponse(BaseModel):
    detail: str


class MessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def reject_blank_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be blank")
        return value


class MessageAuthorRead(ORMModel):
    user_id: int
    username: str


class MessageDetailRead(ORMModel):
    id: int
    conversation_id: int
    sender_id: int
    sender: MessageAuthorRead
    content: str
    created_at: datetime


class MessageListRead(BaseModel):
    messages: list[MessageDetailRead]
    next_cursor: Optional[int] = None


class WSTicketResponse(BaseModel):
    ticket: str
    expires_in: int


class WSMessageSend(MessageCreateRequest):
    type: Literal["message"]


class WSConnected(BaseModel):
    type: Literal["connected"] = "connected"
    conversation_id: int
    user_id: int


class WSError(BaseModel):
    type: Literal["error"] = "error"
    code: str
    detail: str
