
# DocVerify API Documentation

## API access

- Backend: http://127.0.0.1:8001
- Frontend proxy: http://127.0.0.1:8080/api
- Swagger UI: http://127.0.0.1:8001/docs
- OpenAPI specification: http://127.0.0.1:8001/openapi.json

## Authentication

Users register and log in using their account credentials.
Successful login returns an access token.

Protected requests use:

Authorization: Bearer <access_token>

Access is restricted according to the user's role.
An independent reviewer must review another user's submission.

## Authentication endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | /api/register | Register user |
| POST | /api/login | Authenticate user |
| GET | /api/me | Retrieve current user |

## Applicant endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/documents | List own documents |
| POST | /api/documents | Upload document |
| POST | /api/documents/batch | Upload multiple documents |

## Reviewer endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/reviewer/dashboard | Reviewer dashboard |
| GET | /api/reviewer/documents | List pending documents |
| GET | /api/reviewer/documents/{document_id}/file | Open document |
| POST | /api/reviewer/documents/{document_id}/decision | Record human decision |
| POST | /api/reviewer/documents/{document_id}/extraction | Extract document content |
| POST | /api/reviewer/documents/{document_id}/classification | Classify document |
| POST | /api/reviewer/documents/{document_id}/fields | Extract document fields |
| GET | /api/reviewer/documents/{document_id}/report | Read saved AI report |
| POST | /api/reviewer/documents/{document_id}/report | Generate AI report |

## Administrator endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/admin/users | List users |
| PATCH | /api/admin/users/{user_id}/role | Change user role |

## Health endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/health | Application health |
| GET | /api/health/db | Database health |

## Verification workflow

1. An applicant uploads a document.
2. An independent reviewer opens the submission.
3. The AI pipeline extracts, classifies and verifies the document.
4. The generated report provides findings and citations.
5. The reviewer records the final decision separately.

AI findings support human review and do not replace the
reviewer's final approval or rejection.

## Testing

The Swagger UI provides interactive API testing and
request and response schemas.

The endpoint inventory was checked against the running
FastAPI OpenAPI specification on 29 December 2026.
