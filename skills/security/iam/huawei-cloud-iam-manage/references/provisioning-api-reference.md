# API Reference — IAM v5 endpoints used by this skill

All calls are signed by the Huawei Cloud Python SDK (`huaweicloudsdkiam` v5) with `GlobalCredentials`
(AK/SK), plus `security_token` when temporary credentials are used. IAM is a global service.

| SDK method | HTTP | Path | Purpose |
|------------|------|------|---------|
| `client.create_user_v5` | POST | `/v5/users` | Create an IAM user |
| `client.create_group_v5` | POST | `/v5/groups` | Create a user group |
| `client.add_user_to_group_v5` | POST | `/v5/groups/{group_id}/add-user` | Add a user to a group |
| `client.list_users_v5` | GET | `/v5/users` | List users (name-to-ID resolution) |
| `client.list_groups_v5` | GET | `/v5/groups` | List groups (name-to-ID resolution) |

Official documentation:

- CreateUserV5 — https://support.huaweicloud.com/api-iam/CreateUserV5.html
- CreateGroupV5 — https://support.huaweicloud.com/api-iam/CreateGroupV5.html
- AddUserToGroupV5 — https://support.huaweicloud.com/api-iam/AddUserToGroupV5.html
- ListUsersV5 — https://support.huaweicloud.com/api-iam/ListUsersV5.html
- ListGroupsV5 — https://support.huaweicloud.com/api-iam/ListGroupsV5.html

## 1. CreateUserV5 — POST /v5/users

Request body (`CreateUserReqBody`):

| Field | Type | Required | Constraint |
|-------|------|----------|------------|
| `name` | string | Yes | 1–64 chars, must not start with a digit |
| `description` | string | No | 0–255 chars, must not contain `@ # % & < > \ $ ^ *` |
| `enabled` | boolean | No | default `true` |

Response (`user`):

| Field | Description |
|-------|-------------|
| `user_id` | User ID (`uid`) used for membership |
| `user_name` | User name |
| `enabled` | Whether the user is enabled |
| `urn` | IAM URN |
| `created_at` | Creation time |

Relevant error: **409** when a user with the same name already exists. This skill treats 409 as
"reuse": it re-queries `ListUsersV5` and returns the existing `user_id` with `reused: true`.

## 2. CreateGroupV5 — POST /v5/groups

Request body (`CreateGroupReqBody`):

| Field | Type | Required | Constraint |
|-------|------|----------|------------|
| `group_name` | string | Yes | 1–128 chars |
| `description` | string | No | 0–255 chars, same forbidden characters |

Response (`group`):

| Field | Description |
|-------|-------------|
| `group_id` | Group ID (`gid`) used for membership |
| `group_name` | Group name |
| `urn` | IAM URN |
| `created_at` | Creation time |

Relevant error: **409** when a group with the same name exists → re-query and reuse.

## 3. AddUserToGroupV5 — POST /v5/groups/{group_id}/add-user

Path parameter:

| Parameter | Type | Required |
|-----------|------|----------|
| `group_id` | string | Yes |

Request body (`AddUserToGroupReqBody`):

| Field | Type | Required |
|-------|------|----------|
| `user_id` | string | Yes |

Response: empty body on success (`204`-style semantics exposed by the SDK as an empty object).

Relevant error: **409** when the user is already a member → reported as
`membership.status = already_member`, exit code 0.

## 4. ListUsersV5 — GET /v5/users

Query parameters (`ListUsersV5Request`): `limit` (1–100, this skill uses 100), `marker`,
`group_id`, `access_key_id`.

Response: `users[]` plus `page_info.next_marker`. The skill follows `next_marker` until it is empty.

User item fields: `user_id`, `user_name`, `enabled`, `description`, `urn`, `created_at`,
`is_root_user`.

## 5. ListGroupsV5 — GET /v5/groups

Query parameters (`ListGroupsV5Request`): `limit` (1–100), `marker`, `user_id`.

Response: `groups[]` plus `page_info.next_marker`.

Group item fields: `group_id`, `group_name`, `description`, `urn`, `created_at`.

## 6. Error handling matrix

| HTTP status | Typical code | Skill behavior |
|-------------|--------------|----------------|
| 400 | `IAM.0002` / validation | exit 1, print code, `request_id`, message |
| 401 | `APIGW.0301` / token invalid | exit 1; check AK/SK and `HW_SECURITY_TOKEN` pairing |
| 403 | `IAM.0003` / no permission | exit 1; the calling principal lacks one of the 5 actions |
| 409 (create user/group) | `IAM.0240`-style conflict | re-query by name → `reused: true` |
| 409 (add user to group) | conflict / already exists | `already_member`, exit 0 |
| 429 | rate limited | exit 1; the SDK retries 3 times first |
| 5xx | server error | exit 1; `request_id` reported for support |

Error output never contains credential values; it may contain the error code, message, and
`request_id`.

## 7. Local validation (before any API call)

| Input | Rule |
|-------|------|
| user name | 1–64 chars, first char not a digit |
| description | ≤255 chars, forbidden: `@ # % & < > \ $ ^ *` |
| group name | 1–128 chars |
| `list-users`/`list-groups` `--limit` | 1–1000 |
| write sub-commands | require `--confirm` unless `--dry-run` |
