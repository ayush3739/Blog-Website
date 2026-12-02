# Product Requirements Document: BlogPy

## 1. Overview

BlogPy is a full-stack blogging platform that lets users publish, discover, discuss, and save blog posts. The product combines public content browsing with authenticated authoring and engagement features such as comments, replies, likes, bookmarks, newsletter subscription, and contact messaging.

The application is built with Flask, SQLAlchemy, Jinja templates, Bootstrap, Tailwind CSS tooling, CKEditor, Flask-Login, Flask-WTF, Flask-Limiter, SMTP email helpers, and optional Redis-backed OTP/rate-limit storage.

## 2. Problem Statement

Content creators need a simple web application where they can publish rich blog posts, organize posts by categories and tags, and receive feedback from readers. Readers need a clean way to browse, search, interact with, and save content. The platform should support common account flows, protect sensitive actions, and be deployable with local or production database services.

## 3. Goals

- Enable users to register, log in, manage their profile, and reset forgotten passwords.
- Enable authenticated users to create, edit, and delete their own blog posts.
- Enable readers to browse, search, filter, and sort blog posts.
- Enable authenticated engagement through comments, nested replies, likes, and bookmarks.
- Enable public newsletter subscription and contact form submission.
- Provide a deployable Flask application that works locally with SQLite and in production with PostgreSQL-compatible URLs.
- Protect common abuse-prone endpoints with rate limiting and form validation.

## 4. Non-Goals

- Multi-tenant publishing or organization/team management.
- Paid subscriptions, monetization, or content paywalls.
- Real-time collaborative editing.
- Native mobile applications.
- Advanced analytics dashboards.
- Full CMS workflows such as drafts, review queues, scheduled publishing, or revision history.

## 5. Target Users

### Public Reader

A visitor who browses posts without creating an account.

Primary needs:
- View recent and trending posts.
- Search and filter post listings.
- Read full blog posts.
- Subscribe to the newsletter.
- Send a contact message.

### Registered Reader

A logged-in user who reads and interacts with posts.

Primary needs:
- Comment on posts.
- Reply to comments.
- Like posts.
- Bookmark posts.
- Manage their profile.

### Author

A logged-in user who creates and manages blog content.

Primary needs:
- Create rich text posts.
- Assign categories and tags.
- Edit owned posts.
- Delete owned posts.

### Admin

A privileged user with elevated content moderation rights.

Primary needs:
- Edit or delete posts when needed.
- Access restricted administrative actions where implemented.

## 6. User Stories

### Authentication

- As a visitor, I want to register with my name, email, and password so that I can use authenticated features.
- As a registered user, I want to log in with email and password so that I can access my account.
- As a logged-in user, I want to log out so that my session ends safely.
- As a user who forgot my password, I want to receive an OTP by email so that I can reset my password.
- As a user resetting my password, I want password confirmation validation so that I avoid typos.

### Content Discovery

- As a reader, I want to see recent posts on the home page so that I can quickly find new content.
- As a reader, I want to see trending posts based on likes so that I can find popular content.
- As a reader, I want to search posts so that I can find content by keyword.
- As a reader, I want to filter posts by category and tag so that I can narrow the feed.
- As a reader, I want paginated post listings so that long feeds remain usable.

### Post Reading And Engagement

- As a reader, I want to open a post detail page so that I can read the full content.
- As a logged-in user, I want to comment on a post so that I can participate in discussion.
- As a logged-in user, I want to reply to another comment so that discussions can be threaded.
- As a logged-in user, I want to like or unlike a post so that I can express interest.
- As a logged-in user, I want to bookmark or remove a bookmark from a post so that I can save content.

### Content Publishing

- As an author, I want to create posts with title, subtitle, image URL, category, tags, and rich body content so that I can publish complete articles.
- As an author, I want estimated read time to be calculated so that readers know the expected reading effort.
- As an author, I want to edit my posts so that I can correct or update content.
- As an author, I want to delete my posts so that I can remove content I no longer want published.
- As an admin, I want to manage posts beyond my own where allowed so that inappropriate or incorrect content can be handled.

### Profile And Communication

- As a logged-in user, I want to view and update my profile so that my name, email, and bio stay current.
- As a visitor, I want to submit a contact form so that I can reach the site owner.
- As a visitor, I want to subscribe to the newsletter so that I can receive future updates.

## 7. Functional Requirements

### 7.1 Account Registration

- The system must collect name, email, and password.
- The system must validate email format.
- The system must require a password of at least 8 characters.
- The system must reject duplicate email registrations.
- The system must hash passwords before storing them.
- The system must log in a newly registered user after successful registration.

### 7.2 Login And Logout

- The system must authenticate users by email and password.
- The system must display useful errors for unknown emails and incorrect passwords.
- The system must create a logged-in session after successful authentication.
- The system must allow logged-in users to end their session.

### 7.3 Password Reset

- The system must let a user request password reset by email.
- The system must generate and send an OTP to the submitted email.
- The system must verify submitted OTP values.
- The system must store successful OTP verification in session state before allowing password reset.
- The system must require the new password and confirmation to match.
- The system must hash and save the new password.
- The system must clear reset session state after successful reset.

### 7.4 Home Page

- The system must show a list of newest posts.
- The system must show trending posts ordered by like count.
- The system must expose newsletter signup from the home experience.

### 7.5 All Posts Page

- The system must show a paginated feed of posts.
- The system must support keyword search.
- The system must support category filtering.
- The system must support tag filtering.
- The system must support sort behavior where implemented by the route.

### 7.6 Post Detail Page

- The system must display post title, subtitle, image, body, author, date, read time, category, tags, like count, and comments where available.
- The system must support top-level comments.
- The system must support nested replies.
- The system must sanitize comment content before storage or rendering.
- The system must enforce the 300-character comment limit.
- The system must require login for comment submission.

### 7.7 Post Creation

- The system must require login to create a post.
- The system must collect title, subtitle, image URL, body, category, and tags.
- The system must validate image URL format.
- The system must require a selected category.
- The system must support rich text body entry through CKEditor.
- The system must calculate and store read time.
- The system must associate the post with the current user.

### 7.8 Post Editing

- The system must allow post authors to edit their own posts.
- The system must allow admins to edit posts where authorized.
- The system must prefill the post form with existing post data.
- The system must save updated title, subtitle, image URL, body, category, tags, and derived read time.

### 7.9 Post Deletion

- The system must allow post authors to delete their own posts.
- The system must allow admins to delete posts where authorized.
- The system must cascade or otherwise remove dependent comments, likes, and bookmarks according to the data model.

### 7.10 Likes

- The system must require login for liking or unliking posts.
- The system must toggle a like for the current user and selected post.
- The system must prevent duplicate likes from the same user on the same post.
- The system must recalculate or persist the post like count.

### 7.11 Bookmarks

- The system must require login for bookmarking or removing bookmarks.
- The system must toggle a bookmark for the current user and selected post.
- The system must prevent duplicate bookmarks from the same user on the same post.

### 7.12 Profile

- The system must require login to view profile.
- The system must require login to edit profile.
- The system must validate profile email format.
- The system must enforce a maximum bio length of 600 characters.

### 7.13 Contact Form

- The system must collect name, email, optional phone, and message.
- The system must validate required fields and email format.
- The system must send the message through the configured SMTP helper.

### 7.14 Newsletter Subscription

- The system must collect and validate an email address.
- The system must prevent duplicate newsletter subscriptions.
- The system must store subscription timestamp.

### 7.15 SEO And System Pages

- The system must serve a favicon.
- The system must serve the Google verification file.
- The system must serve a sitemap endpoint.
- The system must provide 404, 429, and 500 error handling pages.

## 8. Data Requirements

### User

- `id`
- `email`
- `password`
- `name`
- `bio`
- `is_admin`
- `created_at`

### Blog Post

- `id`
- `author_id`
- `title`
- `subtitle`
- `date`
- `body`
- `img_url`
- `read_time`
- `like_count`
- `category_id`

### Comment

- `id`
- `parent_id`
- `author_id`
- `post_id`
- `text`
- `created_at`

### Like

- `user_id`
- `post_id`

### Bookmark

- `user_id`
- `post_id`

### Category

- `id`
- `name`

### Tag

- `id`
- `name`

### Newsletter Subscription

- `id`
- `email`
- `date_subscribed`

## 9. Permissions And Access Control

| Action | Public | Logged-In User | Post Author | Admin |
|---|---:|---:|---:|---:|
| View home page | Yes | Yes | Yes | Yes |
| View all posts | Yes | Yes | Yes | Yes |
| View post detail | Yes | Yes | Yes | Yes |
| Register/login | Yes | No | No | No |
| Comment/reply | No | Yes | Yes | Yes |
| Like/bookmark | No | Yes | Yes | Yes |
| Create post | No | Yes | Yes | Yes |
| Edit own post | No | No | Yes | Yes |
| Delete own post | No | No | Yes | Yes |
| Edit/delete any post | No | No | No | Yes |
| View/edit profile | No | Yes | Yes | Yes |
| Contact/newsletter | Yes | Yes | Yes | Yes |

## 10. Non-Functional Requirements

### Security

- Passwords must be stored using a secure hash.
- CSRF protection must be enabled for forms.
- Session cookies must be HTTP-only.
- Secure cookies must be enabled in production.
- User-generated comment content must be sanitized.
- Auth, password reset, contact, newsletter, and engagement endpoints should be rate limited.

### Reliability

- The app must initialize required database tables at startup.
- The app must seed default categories and tags at startup.
- The app must fall back to local SQLite where no production database URL is configured.
- The app must normalize `postgres://` URLs to `postgresql://` for SQLAlchemy compatibility.
- Redis-backed features must fall back gracefully where configured fallback behavior exists.

### Performance

- Post listing pages must use pagination.
- Frequently displayed post relationships should be loaded efficiently enough to avoid obvious N+1 issues where practical.
- Static assets should be served through the deployment platform or Flask static handling.

### Usability

- Forms must show validation errors or flash messages for invalid actions.
- Authenticated-only actions must redirect or block unauthenticated users clearly.
- The UI must be responsive across common desktop and mobile screen sizes.

### Compatibility

- The app must support Python 3.10 or newer.
- The app must run locally using SQLite.
- The app must support PostgreSQL-compatible production database URLs.
- The app must be deployable to Vercel using the included configuration.

## 11. Success Metrics

- Users can complete registration, login, logout, and password reset successfully.
- Users can create, edit, delete, search, filter, and read posts without server errors.
- Logged-in users can comment, reply, like, and bookmark posts.
- Duplicate registration, duplicate newsletter subscription, duplicate likes, and duplicate bookmarks are prevented.
- Public pages load successfully after deployment.
- Rate-limited endpoints return a controlled 429 experience under abusive request volume.

## 12. Acceptance Criteria

- A new visitor can register and is redirected to the home page as a logged-in user.
- A registered user can log in and log out.
- A user can request a password reset OTP, verify it, and set a new password.
- A public reader can view home, all posts, about, contact, and post detail pages.
- A public reader can search and filter the all-posts feed.
- A logged-in user can publish a post with category and tags.
- A post author can edit and delete their own post.
- An admin can edit or delete posts where the admin authorization path permits it.
- A logged-in user can add a top-level comment and a nested reply.
- A logged-in user can toggle likes and bookmarks without creating duplicates.
- A visitor can subscribe to the newsletter once.
- A visitor can submit the contact form when SMTP settings are configured.
- The app can run locally with SQLite and deploy with a PostgreSQL-compatible database URL.

## 13. Risks And Constraints

- SMTP and OTP flows depend on correctly configured environment variables and external email delivery.
- Redis-backed OTP and rate-limit behavior depends on available Redis configuration; in-memory fallback may not be suitable for multi-instance production deployments.
- SQLite on Vercel uses `/tmp`, which is ephemeral and not suitable as durable production storage.
- Rich text content requires careful sanitization and rendering rules to avoid unsafe HTML.
- Admin capability depends on the `is_admin` database flag, which needs an operational process for assigning admins.

## 14. Open Questions

- Should posts support draft, published, and archived states?
- Should only admins be allowed to create posts, or should all registered users remain eligible authors?
- Should bookmarked posts be visible on a dedicated saved-posts page?
- Should users be able to delete or edit their own comments?
- Should newsletter subscription trigger a confirmation email?
- Should contact form submissions be stored in the database in addition to being emailed?
- Should media upload be supported instead of requiring an external image URL?
- Should there be an admin dashboard for users, posts, comments, categories, tags, and newsletter subscribers?

## 15. Future Enhancements

- Draft and scheduled publishing workflow.
- Dedicated admin dashboard.
- User-facing bookmark library.
- Comment editing, deletion, moderation, and reporting.
- Image upload and asset management.
- Email confirmation for registration and newsletter subscription.
- Full-text search.
- Post view counts and analytics.
- RSS feed.
- Automated test coverage for routes, forms, and model behavior.
