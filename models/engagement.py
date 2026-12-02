from datetime import datetime
from sqlalchemy import Integer, String, ForeignKey, DateTime
from sqlalchemy.orm import relationship, Mapped, mapped_column

from extensions import db


class Like(db.Model):
    __tablename__ = "likes"
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), primary_key=True)
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey("blog_posts.id"), primary_key=True)
    user = relationship("User", back_populates="likes")
    post = relationship("BlogPost", back_populates="likes")


class BookMark(db.Model):
    __tablename__ = "bookmarks"
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), primary_key=True)
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey("blog_posts.id"), primary_key=True)
    user = relationship("User", back_populates="bookmarks")
    post = relationship("BlogPost", back_populates="bookmarks")


class NewsletterSubs(db.Model):
    __tablename__ = "newsletter_subs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    date_subscribed: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
