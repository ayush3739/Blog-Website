# Database Migration Plan: `User.username` Addition & Backfill

This document describes the schema migration and username backfill plan for adding `User.username` (`users.username`) on **BlogPy**, covering both **local SQLite** (`instance/posts.db`) and **production Neon PostgreSQL**.

---

## 1. Current Automated Startup Behavior (`ensure_user_username_column`)

On application startup, `create_app()` in `main.py` executes the following sequence inside `app.app_context()`:

1. `db.create_all()` — creates any missing tables defined by SQLAlchemy models.
2. `ensure_user_username_column(app, db, User)` (defined in `utils.py`) — idempotently migrates existing `users` tables.
3. `seed_categories_and_tags(app, db, Category, Tag)` — seeds default categories and tags.

### What `ensure_user_username_column` Does

`ensure_user_username_column(app, db, User)` performs four steps:

1. **Table check**: Inspects `db.engine` and returns early if the `users` table does not exist.
2. **Column addition**: Checks `inspector.get_columns("users")`. If `username` is absent, executes:
   ```sql
   ALTER TABLE users ADD COLUMN username VARCHAR(50)
   ```
   and commits immediately.
3. **Backfill**: Queries all rows where `username IS NULL` or `username = ''`:
   ```python
   db.select(User).where((User.username.is_(None)) | (User.username == ""))
   ```
   For each user, it calls `generate_unique_username(user.name, db, User, exclude_user_id=user.id)` and commits the batch.
4. **Unique index creation**: Executes:
   ```sql
   CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username)
   ```
   and commits.

### Important Nuances & Production Considerations

- **Nullable at DB level during auto-migration**: `models/user.py` declares `username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)`, whereas the `ALTER TABLE` statement in `ensure_user_username_column` omits `NOT NULL` so existing rows can be added before backfilling. On PostgreSQL, you can optionally enforce `SET NOT NULL` after backfill (see Section 2).
- **Case sensitivity**: `CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username)` creates a case-sensitive B-tree unique index, while `generate_unique_username()` checks uniqueness case-insensitively (`func.lower(User.username) == candidate.lower()`).
- **Concurrency on serverless/multi-worker startup**: On Vercel or multi-worker deployments, simultaneous cold starts could race on `ALTER TABLE` or backfill. Running the manual migration ahead of deployment avoids startup race conditions on production Neon PostgreSQL.
- **Error handling**: In `main.py`, startup DB initialization is wrapped in `try ... except SQLAlchemyError`, which logs exceptions without crashing app import. Always verify production logs or run the verification queries in Section 4 after deploying.

---

## 2. Production Neon PostgreSQL Migration Options

Database connection URLs are resolved in `config.py` in priority order: `NEON_DATABASE_URL`, `NEON_POSTGRES_URL`, `POSTGRES_URL`, `POSTGRES_PRISMA_URL`, `DATABASE_URL`, and finally local SQLite (`sqlite:///{instance_path}/posts.db`).

### Option A: Manual SQL + Python Backfill (Recommended for Zero-Race Production Cutover)

Run these steps against Neon PostgreSQL **before** (or during) deploying the updated application code:

1. **Back up the database** (e.g., create a Neon branch or snapshot via Neon Console/CLI).
2. **Add the column (nullable initially)**:
   ```sql
   ALTER TABLE users
   ADD COLUMN IF NOT EXISTS username VARCHAR(50);
   ```
3. **Backfill existing users using the app's exact logic** (so normalization, reserved-route checks, and duplicate suffixes match `utils.py`):
   ```bash
   python -c "from main import app; from extensions import db; from models import User; from utils import ensure_user_username_column; ensure_user_username_column(app, db, User)"
   ```
   *(Ensure `NEON_DATABASE_URL` or `DATABASE_URL` is set in your environment when running this command.)*
4. **Enforce `NOT NULL` and ensure the unique index exists**:
   ```sql
   ALTER TABLE users
   ALTER COLUMN username SET NOT NULL;

   CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username
   ON users (username);
   ```

### Option B: Flask-Migrate / Alembic Workflow

`Flask-Migrate==4.1.0` and `alembic==1.18.4` are listed in `requirements.txt`, and `migrate = Migrate()` is initialized in `extensions.py` (`migrate.init_app(app, db)`), though no `migrations/` directory is currently committed in the repository.

If you prefer managing schema changes via Alembic:

1. **Initialize the migrations directory** (one-time setup):
   ```bash
   flask --app main db init
   ```
2. **Generate a migration script**:
   ```bash
   flask --app main db migrate -m "Add username column to users"
   ```
3. **Edit the generated `migrations/versions/<rev>_add_username_column_to_users.py`**:
   - Add `username` as `nullable=True` first (`sa.Column("username", sa.String(length=50), nullable=True)`).
   - Run the Python backfill inside `upgrade()` using `generate_unique_username()` (or bulk-update before altering nullability).
   - Alter `username` to `nullable=False` and create the unique index `ix_users_username`.
   - Note: For local SQLite, Alembic requires `render_as_batch=True` for `ALTER COLUMN` nullability changes.
4. **Apply the migration**:
   ```bash
   flask --app main db upgrade
   ```
   *(If the column was already added by `ensure_user_username_column`, run `flask --app main db stamp head` instead of `upgrade` so Alembic records the current schema without re-applying `ADD COLUMN`.)*

---

## 3. Duplicate Names & Reserved Routes Handling

Username generation and validation are implemented in `utils.py` via `normalize_username`, `is_valid_username`, `generate_unique_username`, and `RESERVED_USERNAMES`.

### Normalization & Format Rules

- **`_USERNAME_PATTERN`**: `^[a-z0-9](?:[a-z0-9_-]{1,28}[a-z0-9])?$`
  - Length: **3 to 30 characters**.
  - Allowed characters: lowercase ASCII letters (`a-z`), digits (`0-9`), hyphens (`-`), and underscores (`_`).
  - Must start and end with an alphanumeric character (`a-z0-9`).
- **`normalize_username(raw)`**:
  1. Strips whitespace and converts to lowercase.
  2. Replaces any run of characters outside `[a-z0-9_-]` with `-`.
  3. Collapses consecutive `-` or `_` (`[-_]{2,}`) into a single `-`.
  4. Strips leading and trailing `-` or `_`.

### Duplicate Name Resolution (`'Hexon'` → `'hexon'`, `'hexon-2'`)

`generate_unique_username(base_name, db, User, exclude_user_id=None)` derives a unique handle from `user.name`:

1. Computes `base = normalize_username(base_name)[:24] or "user"`.
2. If `len(base) < 3` or `base in RESERVED_USERNAMES`, prefixes with `user-`:
   `base = f"user-{base}"[:24].strip("-_") or "user"`.
3. Checks whether `candidate` (starting with `base`) already exists in `users` using a case-insensitive query (`func.lower(User.username) == candidate.lower()`, excluding `exclude_user_id` if provided) **and** is not in `RESERVED_USERNAMES`.
4. If a collision or reserved name is found, it appends an incrementing numeric suffix starting at `2`:
   `candidate = f"{base[:20]}-{suffix}"` (`suffix = 2, 3, 4, ...`).

**Example progression for duplicate display names `"Hexon"`:**
- User 1 (`name="Hexon"`): normalized to `"hexon"` → available → assigned **`"hexon"`**.
- User 2 (`name="Hexon"`): `"hexon"` exists → tries `suffix=2` → assigned **`"hexon-2"`**.
- User 3 (`name="hexon"`): `"hexon"` and `"hexon-2"` exist → tries `suffix=3` → assigned **`"hexon-3"`**.
- Short name (`name="Al"`): `len("al") < 3` → prefixed to **`"user-al"`**.
- Reserved name (`name="Admin"`): `"admin"` is in `RESERVED_USERNAMES` → prefixed to **`"user-admin"`**.

### Reserved Routes (`RESERVED_USERNAMES`)

To prevent user profile URLs from colliding with application routes and static/root endpoints, `utils.py` blocks the following 29 reserved usernames:

```text
register, login, logout, forgot-password, verify-password, reset-password,
favicon.ico, google7b0cbf552929cd5a.html, all-posts, post, new-post, profile,
edit-profile, edit-post, delete, about, contact, like, bookmark,
newsletter-subs, sitemap.xml, robots.txt, too-many-requests, static, api,
admin, user, users
```

Both `is_valid_username()` (used for user-chosen usernames) and `generate_unique_username()` (used for registration/backfill) reject any candidate in `RESERVED_USERNAMES`.

---

## 4. Verification & Rollback SQL

### Verification Queries (Run After Migration)

Run these checks on both **SQLite** and **Neon PostgreSQL**:

1. **Confirm the `username` column exists**:
   - *PostgreSQL*:
     ```sql
     SELECT column_name, data_type, character_maximum_length, is_nullable
     FROM information_schema.columns
     WHERE table_name = 'users' AND column_name = 'username';
     ```
   - *SQLite*:
     ```sql
     PRAGMA table_info(users);
     ```

2. **Confirm no `NULL` or empty usernames remain**:
   ```sql
   SELECT COUNT(*) AS missing_usernames
   FROM users
   WHERE username IS NULL OR TRIM(username) = '';
   -- Expected: 0
   ```

3. **Confirm no duplicate usernames exist (case-insensitive check)**:
   ```sql
   SELECT LOWER(username) AS normalized_username, COUNT(*) AS occurrences
   FROM users
   GROUP BY LOWER(username)
   HAVING COUNT(*) > 1;
   -- Expected: 0 rows
   ```

4. **Confirm unique index `ix_users_username` exists**:
   - *PostgreSQL*:
     ```sql
     SELECT indexname, indexdef
     FROM pg_indexes
     WHERE tablename = 'users' AND indexname = 'ix_users_username';
     ```
   - *SQLite*:
     ```sql
     PRAGMA index_list(users);
     ```

5. **Spot-check backfilled rows**:
   ```sql
   SELECT id, name, username
   FROM users
   ORDER BY id
   LIMIT 20;
   ```

### Rollback SQL

> **Warning**: Rolling back the `username` column while the current `models/user.py` (which maps `User.username` with `nullable=False`) and `ensure_user_username_column()` are deployed will cause startup re-creation or query failures. Roll back the application code to a pre-`username` commit **before** running the database rollback.

- **Neon PostgreSQL Rollback**:
  ```sql
  DROP INDEX IF EXISTS ix_users_username;
  ALTER TABLE users DROP COLUMN IF EXISTS username;
  ```

- **Local SQLite Rollback** (requires SQLite 3.35.0+ for `DROP COLUMN`):
  ```sql
  DROP INDEX IF EXISTS ix_users_username;
  ALTER TABLE users DROP COLUMN username;
  ```
  *(If using an older SQLite build without `DROP COLUMN`, restore from a pre-migration backup of `instance/posts.db`.)*
