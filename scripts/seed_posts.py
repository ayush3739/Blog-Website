"""Merge, validate, and seed generated blog posts into SQLite (local) or Neon PostgreSQL.

Usage:
    python scripts/seed_posts.py --dry-run
    python scripts/seed_posts.py
    python scripts/seed_posts.py --limit 10
"""
import argparse
import glob
import json
import math
import os
import re
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from main import app  # noqa: E402
from extensions import db  # noqa: E402
from models import BlogPost, Category, Tag, User  # noqa: E402
from utils import generate_unique_post_slug  # noqa: E402

SERIES_NAV_MARKER = "<!-- series-nav -->"


def strip_html(html: str) -> str:
    return re.sub(r"<[^>]+>", " ", html or "")


def load_all_batches(batch_glob: str) -> list[dict]:
    files = sorted(glob.glob(batch_glob))
    if not files:
        raise FileNotFoundError(f"No batch files matched: {batch_glob}")

    posts: list[dict] = []
    seen_titles: set[str] = set()
    for path in files:
        with open(path, "r", encoding="utf-8") as f:
            batch = json.load(f)
        if not isinstance(batch, list):
            raise ValueError(f"{path} must contain a JSON array")
        for item in batch:
            title = (item.get("title") or "").strip()
            if not title:
                raise ValueError(f"Empty title in {path}")
            if title.lower() in seen_titles:
                raise ValueError(f"Duplicate title across batches: {title!r}")
            seen_titles.add(title.lower())
            posts.append(item)
    return posts


def build_series_nav_html(series_name: str, items: list[tuple[int, str, str]], current_order: int) -> str:
    lines = [
        SERIES_NAV_MARKER,
        "<hr/>",
        f"<h3>Series: {series_name}</h3>",
        "<p>Explore all parts in this series:</p>",
        "<ol>",
    ]
    for order, post_slug, title in sorted(items, key=lambda x: x[0]):
        if order == current_order:
            lines.append(f"<li><strong>Part {order}: {title} (You are here)</strong></li>")
        else:
            lines.append(f'<li><a href="/post/{post_slug}">Part {order}: {title}</a></li>')
    lines.append("</ol>")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed BlogPy posts from data/batches/*.json")
    parser.add_argument("--dry-run", action="store_true", help="Validate only; do not write to DB")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of posts to insert")
    parser.add_argument(
        "--batches",
        default=os.path.join(ROOT_DIR, "data", "batches", "batch_*.json"),
        help="Glob pattern for batch JSON files",
    )
    args = parser.parse_args()

    items = load_all_batches(args.batches)
    if args.limit > 0:
        items = items[: args.limit]

    print(f"Loaded {len(items)} posts from batches.")

    with app.app_context():
        users_by_email = {
            u.email.lower(): u
            for u in db.session.execute(db.select(User)).scalars().all()
        }
        cats_by_name = {
            c.name.lower(): c
            for c in db.session.execute(db.select(Category)).scalars().all()
        }
        tags_by_name = {
            t.name.lower(): t
            for t in db.session.execute(db.select(Tag)).scalars().all()
        }

        errors: list[str] = []
        for idx, item in enumerate(items, start=1):
            email = (item.get("author_email") or "").strip().lower()
            cat_name = (item.get("category") or "").strip().lower()
            title = (item.get("title") or "").strip()
            subtitle = (item.get("subtitle") or "").strip()
            img_url = (item.get("img_url") or "").strip()

            if email not in users_by_email:
                errors.append(f"[{idx}] Unknown author_email: {email}")
            if cat_name not in cats_by_name:
                errors.append(f"[{idx}] Unknown category: {item.get('category')}")
            if len(title) > 250 or len(subtitle) > 250 or len(img_url) > 250:
                errors.append(f"[{idx}] Field exceeds 250 chars: {title[:40]}")
            for t in item.get("tags") or []:
                if t.strip().lower() not in tags_by_name:
                    errors.append(f"[{idx}] Unknown tag {t!r} on {title[:40]}")

        if errors:
            for e in errors[:20]:
                print("ERROR:", e)
            raise SystemExit(f"Validation failed with {len(errors)} error(s).")

        print("Validation passed with 0 errors.")
        if args.dry_run:
            return

        inserted_ids: list[int] = []
        skipped = 0
        series_map: dict[str, list[tuple[int, int, str]]] = {}

        for item in items:
            title = item["title"].strip()
            existing = db.session.execute(
                db.select(BlogPost).where(BlogPost.title == title)
            ).scalar_one_or_none()

            if existing:
                skipped += 1
                post = existing
            else:
                body = item["body"].strip()
                word_count = len(strip_html(body).split())
                read_time = max(1, math.ceil(word_count / 200))
                author = users_by_email[item["author_email"].strip().lower()]
                category = cats_by_name[item["category"].strip().lower()]
                tag_objs = [
                    tags_by_name[t.strip().lower()]
                    for t in (item.get("tags") or [])
                    if t.strip().lower() in tags_by_name
                ]

                post = BlogPost(
                    title=title,
                    slug=generate_unique_post_slug(title, db, BlogPost),
                    subtitle=item["subtitle"].strip(),
                    date=item["date"].strip(),
                    body=body,
                    img_url=item["img_url"].strip(),
                    author=author,
                    category=category,
                    read_time=read_time,
                    like_count=0,
                )
                post.tags = tag_objs
                db.session.add(post)
                db.session.flush()
                inserted_ids.append(post.id)

            series_name = item.get("series_name")
            series_order = item.get("series_order")
            if series_name and series_order is not None:
                series_map.setdefault(series_name, []).append((int(series_order), post.id, post.slug, post.title))

        db.session.commit()

        # Pass 2: link series navigation
        for series_name, parts in series_map.items():
            nav_items = [(order, slug, title) for order, _, slug, title in parts]
            for order, post_id, _, _ in parts:
                post = db.session.get(BlogPost, post_id)
                if not post:
                    continue
                base_body = post.body.split(SERIES_NAV_MARKER)[0].rstrip()
                nav_html = build_series_nav_html(series_name, nav_items, order)
                post.body = f"{base_body}\n\n{nav_html}"

        db.session.commit()

        manifest_path = os.path.join(ROOT_DIR, "data", "seeded_post_manifest.json")
        os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump({"inserted_ids": inserted_ids, "skipped": skipped}, f, indent=2)

        print(f"Done! Inserted: {len(inserted_ids)}, Skipped (existing): {skipped}, Series linked: {len(series_map)}")


if __name__ == "__main__":
    main()
