## Environment Variables

### Core Configuration

#### `JWT_SECRET_KEY`
A string of random characters used to encrypt access and refresh tokens. Use different keys for Production and Staging.

#### `DB_SERVICE_URL`
The URL to connect to our database service (e.g., `http://localhost:8000`)

#### `DB_SERVICE_TOKEN`
Token to authenticate with the database service

#### `OTP_SERVICE_URL`
Base URL of the OTP lambda (the same value the frontend uses as `VITE_APP_OTP_SERVICE`). Phone logins are only marked validated after the backend confirms the OTP here.

### Business Logic

#### `DEFAULT_ACADEMIC_YEAR` *(optional)*
The default academic year for student records. Defaults to `"2025-2026"` if not specified.

### AWS Integration

#### `SQS_ACCESS_KEY`, `SQS_SECRET_ACCESS_KEY`
Optional. AWS access keys for sending SQS messages from a local run. Leave unset on Lambda: the function sends with its own IAM role (see `templates/*.yaml`).

#### `AWS_SQS_URL`
The URL to send SQS messages for logging attendance (v1 BQ)

### Partner login

#### `PARTNER_KEYS` *(optional)*
JSON list of partners allowed to call `POST /partner/login`, for example
`[{"name": "KV", "auth_group": "KVStudents", "batch_id": "KVStudents_2026_G10", "key_sha256": "<hex>"}]`.
Store only the SHA-256 of each API key, never the key. The key decides the auth group. `batch_id` is optional: students created on their first partner login are added to it. Empty (`[]`, the default) turns partner login off.

#### `PORTAL_FRONTEND_URL`
Base URL of the portal frontend. Partner login returns `<PORTAL_FRONTEND_URL>/partner?code=...`.
