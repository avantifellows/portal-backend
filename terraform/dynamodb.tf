# Short-lived counters shared by every worker and task (app/services/login_attempts.py).
# Holds only keyed hashes, no student ids or dates.
resource "aws_dynamodb_table" "login_attempts" {
  name         = "portal-backend-${var.environment}-login-attempts"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}
