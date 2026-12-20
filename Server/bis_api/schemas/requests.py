"""Request schemas shared by the BIS Inspector API endpoints."""

from typing import Optional

from pydantic import BaseModel, Field


class SearchReq(BaseModel):
    query: str
    dept: Optional[str] = None
    kind: Optional[str] = None
    standard_id: Optional[str] = None
    limit: int = Field(default=10, ge=1, le=50)


class RecommendReq(BaseModel):
    description: str
    language: str = "en"
    top_k: int = Field(default=6, ge=1, le=12)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatReq(BaseModel):
    messages: list[ChatMessage]
    selected_standards: list[str] = Field(default_factory=list)
    language: str = "auto"  # "auto" answers in the language of the question
    session_id: Optional[str] = None


class TenderGenerateReq(BaseModel):
    title: str = "Technical Tender Specification"
    organization: str = "Procurement Department"
    buyer: str = ""
    reference_no: str = ""
    quantity: str = ""
    delivery_location: str = ""
    delivery_period: str = ""
    requirements: str = ""
    testing: str = ""
    certification: str = ""
    inspection: str = ""
    warranty: str = ""
    selected_standards: list[str] = Field(default_factory=list)
    language: str = "en"
    template: str = "government"
    draft_id: Optional[str] = None


class SignupReq(BaseModel):
    name: str
    email: str
    password: str = Field(min_length=6)
    organization: str = ""


class LoginReq(BaseModel):
    email: str
    password: str


class BasketReq(BaseModel):
    items: list[dict] = Field(default_factory=list)


class DraftReq(BaseModel):
    data: dict = Field(default_factory=dict)
    title: str = ""
