from datetime import datetime
from sqlalchemy import Integer, String, Text, ForeignKey, DateTime, Boolean
from sqlalchemy.orm import relationship, Mapped, mapped_column

from extensions import db


class CommunityPost(db.Model):
    __tablename__ = "community_posts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    author_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    author = relationship("User", back_populates="community_posts")

    title: Mapped[str] = mapped_column(String(180), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    flair: Mapped[str] = mapped_column(String(40), nullable=False, default="Discussion")
    like_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    solved_comment_id: Mapped[int] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    comments = relationship("CommunityComment", back_populates="post", cascade="all, delete-orphan")
    likes = relationship("CommunityLike", back_populates="post", cascade="all, delete-orphan")
    poll_options = relationship("CommunityPollOption", back_populates="post", cascade="all, delete-orphan", order_by="CommunityPollOption.id")
    poll_votes = relationship("CommunityPollVote", back_populates="post", cascade="all, delete-orphan")


class CommunityComment(db.Model):
    __tablename__ = "community_comments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey("community_posts.id"), nullable=False)
    author_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    parent_id: Mapped[int] = mapped_column(Integer, ForeignKey("community_comments.id"), nullable=True)

    text: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    post = relationship("CommunityPost", back_populates="comments")
    author = relationship("User", back_populates="community_comments")
    parent = relationship("CommunityComment", remote_side="CommunityComment.id", back_populates="replies")
    replies = relationship("CommunityComment", back_populates="parent", cascade="all, delete-orphan")


class CommunityLike(db.Model):
    __tablename__ = "community_likes"
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), primary_key=True)
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey("community_posts.id"), primary_key=True)

    user = relationship("User", back_populates="community_likes")
    post = relationship("CommunityPost", back_populates="likes")


class CommunityPollOption(db.Model):
    __tablename__ = "community_poll_options"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey("community_posts.id"), nullable=False)
    text: Mapped[str] = mapped_column(String(160), nullable=False)
    vote_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    post = relationship("CommunityPost", back_populates="poll_options")


class CommunityPollVote(db.Model):
    __tablename__ = "community_poll_votes"
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), primary_key=True)
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey("community_posts.id"), primary_key=True)
    option_id: Mapped[int] = mapped_column(Integer, ForeignKey("community_poll_options.id"), nullable=False)

    post = relationship("CommunityPost", back_populates="poll_votes")
